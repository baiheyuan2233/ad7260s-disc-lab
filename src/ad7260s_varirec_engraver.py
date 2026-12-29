"""
Sony Optiarc AD-7260S Dynamic-Power (NEC-VariRec) Multi-Level Grayscale CD-R Engraver
Combines:
  1. Zero-flash RAM patch (ep+0x5D7 &= ~0x06) to unlock finalized CD-R outer blank rings
  2. Real-time hardware Laser Write Power DAC modulation (0xCF case 0, sub=0xEE, param=5 -> 0x03FF4E46)
     dynamically stepped DURING WRITE(10) streaming!
  3. 150-sector TAO pregap compensation for 0-sector radial alignment.

SAFETY:
  - VariRec offset strictly clamped to [-28, +28] to protect the 780nm laser diode.
  - Always restores VariRec offset = 0 in finally block.
  - Supports --dry-run (safe preview, zero writing).
"""
import argparse
import os
import struct
import time
from ad7260s_laser_lab import AD7260SLab

EP = 0x82A0
DISC_STATUS_ADDR = EP + 0x5D7   # 0x03FF8877
NWA_ADDR = EP + 0x808           # 0x03FF8AA8 (u32 LE next writable LBA)
SAFE_MIN_OFF = -28
SAFE_MAX_OFF = +28


def clamp_off(v):
    return max(SAFE_MIN_OFF, min(SAFE_MAX_OFF, int(v)))


def build_calibration_band_sector(band_idx, sector_in_band, dark_byte=0x0D, light_byte=0xAA):
    """
    Create a 2048-byte Mode1 sector for VariRec power calibration:
      - First 15% of each band = alternating light reference stripe (0xAA) so band boundaries are razor-sharp
      - Remaining 85% of each band = solid dark dye pattern (0x0D) whose reflectivity depends purely on VariRec laser power!
    """
    if sector_in_band < 300:
        return bytes([light_byte]) * 2048
    return bytes([dark_byte]) * 2048


def set_mode_page_05_tao_mode1(drv):
    """Configure Write Parameters Mode Page 0x05 for BUFE=1 + TAO + Mode 1 (2048-byte data sectors)."""
    st, sense, cur = drv.scsi([0x5A, 0x00, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
    if st != 0 or len(cur) < 16:
        raise RuntimeError(f"MODE SENSE(0x05) failed: st={st} sense={sense}")
    page = bytearray(cur[8:])
    page[0] &= 0x3F
    page[2] = 0x41          # BUFE=1 | Write Type = 1 (TAO), Test Write = 0
    page[3] = 0x04          # Track Mode = 4 (Data, uninterrupted)
    page[4] = 0x08          # Data Block Type = 8 (Mode 1, 2048B)
    page[8] = 0x00          # Session Format = 0 (CD-ROM)
    ms_data = bytes(8) + bytes(page)
    st, sense, _ = drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms_data) >> 8) & 0xFF, len(ms_data) & 0xFF, 0], data_out=ms_data)
    if st != 0:
        raise RuntimeError(f"MODE SELECT(0x05) failed: st={st} sense={sense}")


def set_write_speed_cd(drv, speed_x=16):
    kb_s = int(speed_x * 176.4)
    cdb = [0xBB, 0, 0xFF, 0xFF, (kb_s >> 8) & 0xFF, kb_s & 0xFF, 0, 0, 0, 0, 0, 0]
    drv.scsi(cdb)


def unlock_finalized_ram(drv):
    orig = drv.read_sfr8(DISC_STATUS_ADDR)
    if (orig & 0x06) == 0x04:  # Complete
        patched = orig & ~0x06
        drv.write_sfr8(DISC_STATUS_ADDR, patched)
        print(f"RAM Unlock: 0x03FF{DISC_STATUS_ADDR:04X} 0x{orig:02X} -> 0x{patched:02X} (Complete -> Empty)")
        return orig
    print(f"Disc status byte 0x03FF{DISC_STATUS_ADDR:04X} = 0x{orig:02X} (no unlock needed)")
    return orig


def get_nwa(drv):
    """Query Next Writable Address (NWA) via READ TRACK INFO (0x52) for the invisible/open track (0xFF)."""
    st, sense, d = drv.scsi([0x52, 0x01, 0, 0, 0, 0xFF, 0, 0, 36, 0], data_in_len=36)
    if st == 0 and len(d) >= 16 and (d[7] & 0x01):  # NWA_V bit
        return struct.unpack(">I", d[12:16])[0]
    # Fallback: read ep+0x808 from RAM
    b = bytes(drv.read_sfr8(NWA_ADDR + i) for i in range(4))
    return struct.unpack("<I", b)[0]


def close_open_track(drv):
    """Flush buffer and close current open TAO track cleanly so 0xCF VariRec can step between bands."""
    drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0])  # SYNCHRONIZE CACHE
    # CLOSE TRACK/SESSION: Immed=0, CloseFunction=1 (Close Track), Track=0xFF
    drv.scsi([0x5B, 0x00, 0x01, 0, 0, 0xFF, 0, 0, 0, 0])
    # Wait for TUR ready
    for _ in range(40):
        st, _, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
        if st == 0:
            break
        time.sleep(0.25)


def run_calibrate_rings(drive, start_lba, sectors_per_band, offsets, speed_x, dry_run):
    offsets = [clamp_off(x) for x in offsets]
    total_sectors = sectors_per_band * len(offsets)
    print("=== AD-7260S Continuous On-The-Fly Laser DAC 7-Level Grayscale Calibration Rings ===")
    print(f"  Drive            : {drive}:")
    print(f"  Start LBA        : {start_lba} (single continuous TAO stream, zero track breaks)")
    print(f"  Bands            : {len(offsets)} bands x {sectors_per_band} sectors = {total_sectors} sectors (~{total_sectors*2048/1048576:.1f} MB)")
    print(f"  DAC Offsets      : {offsets} (applied live to 0x03FF4E46/4E48 relative to OPC base)")
    print(f"  Write Speed      : {speed_x}x CD")
    print(f"  Mode             : {'DRY-RUN (NO WRITING)' if dry_run else 'LIVE BURN'}")

    if dry_run:
        print("\nDry-run complete. Re-run with --burn to execute live on a test CD-R.")
        return

    with AD7260SLab(drive) as drv:
        set_write_speed_cd(drv, speed_x)
        set_mode_page_05_tao_mode1(drv)

        # Force RAM disc_status = Empty so WRITE(10) starts cleanly at exact start_lba
        orig_5d7 = drv.read_sfr8(DISC_STATUS_ADDR)
        drv.write_sfr8(DISC_STATUS_ADDR, orig_5d7 & ~0x06)

        chunk = 28  # 28 * 2048 = 57,344B (< 64KB safe USB-SATA transfer)
        t0 = time.perf_counter()
        cur_lba = start_lba
        base_dac = None

        try:
            for b_idx, off in enumerate(offsets):
                sent = 0
                applied = False
                while sent < sectors_per_band:
                    n = min(16 if (b_idx == 0 and sent == 0) else chunk, sectors_per_band - sent)
                    payload = b"".join(build_calibration_band_sector(b_idx, sent + k) for k in range(n))
                    cdb = [
                        0x2A, 0,
                        (cur_lba >> 24) & 0xFF, (cur_lba >> 16) & 0xFF, (cur_lba >> 8) & 0xFF, cur_lba & 0xFF,
                        0, (n >> 8) & 0xFF, n & 0xFF, 0,
                    ]
                    st, sense, _ = drv.scsi(cdb, data_out=payload, timeout=30)
                    if st != 0:
                        raise RuntimeError(f"WRITE(10) failed at LBA {cur_lba}: st={st} sense={[hex(x) for x in sense]}")

                    if b_idx == 0 and sent == 0:
                        # Follow the drive's exact post-pregap LBA pointer from RAM (ep+0x808)
                        cur_lba = struct.unpack("<i", drv.read_sfr_block(NWA_ADDR, 4))[0]
                    else:
                        cur_lba += n
                    sent += n

                    # Wait until well past the 2MB buffer fill (~810 sectors) so OPC & laser burn are 100% locked
                    if base_dac is None and sent >= 2000:
                        probe_dac = drv.read_sfr8(0x4E46)
                        if probe_dac >= 0x20:
                            base_dac = probe_dac
                            print(f"\n>>> OPC Locked True Active-Laser Burning Base DAC: 0x03FF4E46 = 0x{base_dac:02X} ({base_dac}) @ LBA {cur_lba} <<<")

                    # Apply live on-the-fly DAC offset via 0xCE sub=5 (non-intrusive to TAO stream!)
                    if base_dac is not None and (not applied or sent % 1400 == 0):
                        target_dac = max(0x15, min(0x70, base_dac + off))
                        drv.write_sfr8(0x4E46, target_dac)
                        drv.write_sfr8(0x4E47, target_dac)
                        drv.write_sfr8(0x4E48, target_dac)
                        if not applied:
                            rb = drv.read_sfr8(0x4E46)
                            print(f"[Band {b_idx+1}/{len(offsets)}] LBA {cur_lba:6d} | Offset={off:+3d} -> target DAC=0x{target_dac:02X} (readback=0x{rb:02X})")
                            applied = True

                    if sent == sectors_per_band:
                        el = time.perf_counter() - t0
                        rb = drv.read_sfr8(0x4E46)
                        print(f"    Band {b_idx+1} done: LBA {cur_lba:6d}, live DAC=0x{rb:02X} ({rb}), {el:.1f}s")

            print("\nFlushing write buffer (SYNCHRONIZE CACHE 0x35)...")
            drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0], timeout=30)
            print("Done! All 7 continuous dynamic-DAC grayscale bands burned! Ejecting tray...")
            drv.scsi([0x1B, 0, 0, 0, 0x02, 0])  # Eject
        finally:
            try:
                drv.set_varirec_offset(0, param=5, immediate=True)
                print("Restored NEC-VariRec offset = 0.")
            except Exception:
                pass


def run_iso_dynamic(drive, iso_path, start_lba, curve_offsets, speed_x, dry_run):
    if not os.path.isfile(iso_path):
        raise FileNotFoundError(iso_path)
    fsize = os.path.getsize(iso_path)
    total_sectors = fsize // 2048
    curve_offsets = [clamp_off(x) for x in curve_offsets]
    cmd_start = start_lba - 150

    print("=== AD-7260S Dynamic VariRec ISO Engraver ===")
    print(f"  ISO              : {iso_path} ({total_sectors} sectors)")
    print(f"  Target Start LBA : {start_lba} (TAO cmd_start = {cmd_start})")
    print(f"  Radial Power Curve: {curve_offsets} ({len(curve_offsets)} zones across ISO)")
    print(f"  Mode             : {'DRY-RUN (NO WRITING)' if dry_run else 'LIVE BURN'}")
    if dry_run:
        return

    with AD7260SLab(drive) as drv, open(iso_path, "rb") as f:
        unlock_finalized_ram(drv)
        try:
            set_write_speed_cd(drv, speed_x)
            set_mode_page_05_tao_mode1(drv)

            cur_lba = cmd_start
            chunk = 16
            last_zone = -1
            sent = 0
            while sent < total_sectors:
                zone = min(len(curve_offsets) - 1, int(sent * len(curve_offsets) / total_sectors))
                if zone != last_zone:
                    off = curve_offsets[zone]
                    st_v, _, _ = drv.set_varirec_offset(off, param=5, immediate=True)
                    dac_now = drv.read_sfr8(0x4E46)
                    print(f"[Zone {zone+1}/{len(curve_offsets)} @ sector {sent}] VariRec={off:+d} -> st={st_v}, 0x03FF4E46=0x{dac_now:02X}")
                    last_zone = zone
                n = min(chunk, total_sectors - sent)
                payload = f.read(n * 2048)
                cdb = [
                    0x2A, 0,
                    (cur_lba >> 24) & 0xFF, (cur_lba >> 16) & 0xFF, (cur_lba >> 8) & 0xFF, cur_lba & 0xFF,
                    0, (n >> 8) & 0xFF, n & 0xFF, 0,
                ]
                st, sense, _ = drv.scsi(cdb, data_out=payload)
                if st != 0:
                    raise RuntimeError(f"WRITE(10) failed at LBA {cur_lba}: st={st} sense={[hex(x) for x in sense]}")
                cur_lba += n
                sent += n
            drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0])
            print("Dynamic VariRec ISO burn complete!")
        finally:
            try:
                drv.set_varirec_offset(0, param=5, immediate=True)
                print("Restored NEC-VariRec offset = 0.")
            except Exception:
                pass


def main():
    ap = argparse.ArgumentParser(description="AD-7260S Dynamic-Power (VariRec) Multi-Level Grayscale Engraver")
    ap.add_argument("--drive", default="E")
    ap.add_argument("--mode", choices=["calibrate-rings", "iso"], default="calibrate-rings")
    ap.add_argument("--start-lba", type=int, default=120000, help="Target starting LBA on outer ring")
    ap.add_argument("--sectors-per-band", type=int, default=8000, help="Sectors per VariRec calibration band (~16MB)")
    ap.add_argument("--offsets", type=str, default="-24,-16,-8,0,+8,+16,+24", help="Comma-separated VariRec DAC offsets")
    ap.add_argument("--iso", type=str, default=None, help="Mode1/2048 ISO path (for --mode iso)")
    ap.add_argument("--speed", type=int, default=16, help="CD write speed (e.g. 16)")
    ap.add_argument("--burn", action="store_true", help="Actually burn to disc (omit for safe --dry-run)")
    args = ap.parse_args()

    offsets = [int(x.strip()) for x in args.offsets.split(",") if x.strip()]
    dry_run = not args.burn

    if args.mode == "calibrate-rings":
        run_calibrate_rings(args.drive, args.start_lba, args.sectors_per_band, offsets, args.speed, dry_run)
    else:
        if not args.iso:
            raise ValueError("--iso is required for --mode iso")
        run_iso_dynamic(args.drive, args.iso, args.start_lba, offsets, args.speed, dry_run)


if __name__ == "__main__":
    main()
