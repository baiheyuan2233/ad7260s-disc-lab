"""
Burn pre-generated CIRC-deinterleaved vintage map track (map_outer_145k_355k.bin)
onto the blank outer ring of the finalized CD-R (LBA 145,000 .. 355,000) on Sony AD-7260S.
"""
import os
import struct
import time
from ad7260s_ctl import AD7260S

EP = 0x82A0
START_LBA = 145000
BIN_PATH = r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research\map_outer_145k_355k.bin"
CHUNK_SEC = 26  # 26 * 2352 = 61,152 bytes (< 64KB safe USB-SATA transfer!)


def main():
    fsize = os.path.getsize(BIN_PATH)
    total_sec = fsize // 2352
    print(f"Loaded track: {BIN_PATH} ({total_sec} sectors, {fsize/1048576:.1f} MB)")

    with AD7260S("E") as drv:
        # Close tray & wait for disc ready
        drv.scsi([0x1B, 0, 0, 0, 0x03, 0], timeout=20)
        print("Waiting for disc ready...")
        for _ in range(30):
            st, sense, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
            if st == 0:
                break
            time.sleep(0.5)
        print(f"TUR: st={st}, sense={[hex(x) for x in sense]}")
        if st != 0:
            raise RuntimeError("Disc not ready! Please place the CD-R on the tray and retry.")

        # Set 16x write speed (2822 KB/s) for crisp high-contrast pits
        spd = 2822
        drv.scsi([0xBB, 0, 0xFF, 0xFF, (spd >> 8) & 0xFF, spd & 0xFF, 0, 0, 0, 0, 0, 0])

        # Mode Select(10): REAL BURN (TestWrite=0), TAO, Raw Audio 2352 (unscrambled)
        st, sense, mp = drv.scsi([0x5A, 0, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
        page = bytearray(mp[8:])
        page[0] &= 0x3F
        page[2] = 0x40 | 0x01  # BUFE=1, TestWrite=0, WriteType=1 (TAO)
        page[3] = 0x00         # Audio
        page[4] = 0x00         # Raw 2352 unscrambled
        page[8] = 0x00
        ms_data = bytes(8) + bytes(page)
        st2, sense2, _ = drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms_data) >> 8) & 0xFF, len(ms_data) & 0xFF, 0], data_out=ms_data)
        print(f"MODE SELECT(10) TAO Raw Audio REAL BURN: st={st2}, sense={[hex(x) for x in sense2]}")
        if st2 != 0:
            raise RuntimeError(f"MODE SELECT failed: {sense2}")

        orig_5d7 = drv.read_sfr8(EP + 0x5D7)
        drv.write_sfr8(EP + 0x5D7, orig_5d7 & ~0x06)

        t0 = time.time()
        try:
            with open(BIN_PATH, "rb") as f:
                # 1st chunk (16 sectors) at START_LBA
                first_cnt = 16
                data0 = f.read(first_cnt * 2352)
                cdb0 = [0x2A, 0, (START_LBA >> 24) & 0xFF, (START_LBA >> 16) & 0xFF, (START_LBA >> 8) & 0xFF, START_LBA & 0xFF, 0, 0, first_cnt, 0]
                stw, sensew, _ = drv.scsi(cdb0, data_out=data0, timeout=30)
                print(f"First WRITE(10) LBA={START_LBA}: st={stw}, sense={[hex(x) for x in sensew]}")
                if stw != 0:
                    raise RuntimeError(f"First write failed: {sensew}")

                # Read expected next LBA (+150 pregap + 16)
                cur_lba = struct.unpack("<i", drv.read_sfr_block(EP + 0x808, 4))[0]
                # Skip 150 sectors in file so the physical geometry aligns with cur_lba!
                f.seek((first_cnt + 150) * 2352)
                remaining = total_sec - (first_cnt + 150)
                written = first_cnt
                print(f"Streaming {remaining} sectors from LBA {cur_lba} (~3 min at 16x)...")

                last_pct = -1
                while remaining > 0:
                    cnt = min(CHUNK_SEC, remaining)
                    buf = f.read(cnt * 2352)
                    if len(buf) < cnt * 2352:
                        break
                    cdb = [0x2A, 0, (cur_lba >> 24) & 0xFF, (cur_lba >> 16) & 0xFF, (cur_lba >> 8) & 0xFF, cur_lba & 0xFF, 0, 0, cnt, 0]
                    stw, sensew, _ = drv.scsi(cdb, data_out=buf, timeout=30)
                    if stw != 0:
                        print(f"ERROR at LBA={cur_lba}: st={stw}, sense={[hex(x) for x in sensew]}")
                        break
                    cur_lba += cnt
                    remaining -= cnt
                    written += cnt
                    pct = int(written * 100 / total_sec)
                    if pct >= last_pct + 10:
                        last_pct = pct
                        elapsed = time.time() - t0
                        print(f"  Progress: {pct:3d}% | LBA {cur_lba} | {elapsed:.1f}s")

            print("Flushing cache (SYNCHRONIZE CACHE 0x35)...")
            sts, senses, _ = drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0], timeout=60)
            print(f"SYNC CACHE: st={sts}, sense={[hex(x) for x in senses]} (total {time.time()-t0:.1f}s)")
            for _ in range(30):
                stt, _, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
                if stt == 0:
                    break
                time.sleep(0.5)
        finally:
            drv.write_sfr8(EP + 0x5D7, orig_5d7)

        ste, _, _ = drv.scsi([0x1B, 0, 0, 0, 0x02, 0])
        print(f"EJECT: st={ste}")


if __name__ == "__main__":
    main()
