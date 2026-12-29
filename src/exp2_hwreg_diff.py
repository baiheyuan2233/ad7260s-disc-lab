"""
Experiment 2: Capture 4KB Optical/Servo Hardware Register Bank (0x03FF4000..0x03FF4FFF)
across physical states and compute full byte-level diff.
"""
import os
import struct
import time
from ad7260s_laser_lab import AD7260SLab

OUT_DIR = r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research"


def dump_bank(drv, name):
    st, sense, data = drv.read_hwreg_bulk(0, 4096)
    if st != 0:
        raise RuntimeError(f"read_hwreg_bulk failed for {name}: st={st} sense={sense}")
    path = os.path.join(OUT_DIR, f"hwreg_{name}.bin")
    with open(path, "wb") as f:
        f.write(data)
    return data


def main():
    with AD7260SLab("E") as drv:
        # Check capacity so we seek within valid disc bounds
        st, sense, cap = drv.scsi([0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0], data_in_len=8)
        max_lba = struct.unpack(">I", cap[:4])[0] if (st == 0 and len(cap) >= 4) else 50000
        print(f"Disc READ CAPACITY: max_lba={max_lba} (st={st})")

        # State 1: Disc loaded, right now
        d_loaded = dump_bank(drv, "disc_loaded")

        # State 2: Seek to inner LBA 0 + Read 1 sector
        drv.scsi([0x2B, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        drv.scsi([0x28, 0, 0, 0, 0, 0, 0, 0, 1, 0], data_in_len=2048)
        d_inner = dump_bank(drv, "seek_inner")

        # State 3: Seek to outer LBA (min(max_lba - 16, 150000))
        outer_lba = max(1000, min(max_lba - 16, 150000))
        drv.scsi([0x2B, 0, (outer_lba >> 24) & 0xFF, (outer_lba >> 16) & 0xFF, (outer_lba >> 8) & 0xFF, outer_lba & 0xFF, 0, 0, 0, 0])
        drv.scsi([0x28, 0, (outer_lba >> 24) & 0xFF, (outer_lba >> 16) & 0xFF, (outer_lba >> 8) & 0xFF, outer_lba & 0xFF, 0, 0, 1, 0], data_in_len=2048)
        d_outer = dump_bank(drv, "seek_outer")

        # State 4: Stop spindle (START STOP UNIT: LoEj=0, Start=0)
        drv.scsi([0x1B, 0, 0, 0, 0x00, 0])
        time.sleep(1.5)
        d_stopped = dump_bank(drv, "disc_stopped")

    # Load nodisc baseline
    nodisc_path = os.path.join(OUT_DIR, "hwreg_nodisc_closed.bin")
    with open(nodisc_path, "rb") as f:
        d_nodisc = f.read()

    # Diff analysis
    print("\n=== Diff 1: No-Disc Idle vs Active Inner Seek (Spinning + Laser + Servo Locked) ===")
    diffs_active = [i for i in range(4096) if d_nodisc[i] != d_inner[i]]
    print(f"Total changed bytes: {len(diffs_active)} / 4096")
    # Group by 256-byte page (0x4000, 0x4100, ..., 0x4F00)
    pages = {}
    for off in diffs_active:
        p = off & 0xFF00
        pages.setdefault(p, []).append(off)
    for p in sorted(pages):
        offs = pages[p]
        sample = ", ".join(f"{0x4000+o:04X}:{d_nodisc[o]:02X}->{d_inner[o]:02X}" for o in offs[:10])
        more = f" (+{len(offs)-10} more)" if len(offs) > 10 else ""
        print(f"  Page 0x03FF{0x4000+p:04X} ({len(offs):3d} bytes): {sample}{more}")

    print("\n=== Diff 2: Active Spinning (Inner) vs Stopped Spindle (Disc Loaded) ===")
    diffs_spin = [i for i in range(4096) if d_inner[i] != d_stopped[i]]
    print(f"Total changed bytes: {len(diffs_spin)} / 4096")
    pages_s = {}
    for off in diffs_spin:
        p = off & 0xFF00
        pages_s.setdefault(p, []).append(off)
    for p in sorted(pages_s):
        offs = pages_s[p]
        sample = ", ".join(f"{0x4000+o:04X}:{d_inner[o]:02X}->{d_stopped[o]:02X}" for o in offs[:10])
        more = f" (+{len(offs)-10} more)" if len(offs) > 10 else ""
        print(f"  Page 0x03FF{0x4000+p:04X} ({len(offs):3d} bytes): {sample}{more}")

    print("\n=== Diff 3: Inner Seek (LBA 0) vs Outer Seek (LBA {}) ===".format(outer_lba))
    diffs_pos = [i for i in range(4096) if d_inner[i] != d_outer[i]]
    print(f"Total changed bytes: {len(diffs_pos)} / 4096")
    for off in diffs_pos[:60]:
        print(f"  0x03FF{0x4000+off:04X} (ep-0x{0x42A0-off:04X}): inner=0x{d_inner[off]:02X}  outer=0x{d_outer[off]:02X}  stopped=0x{d_stopped[off]:02X}  nodisc=0x{d_nodisc[off]:02X}")
    if len(diffs_pos) > 60:
        print(f"  ... ({len(diffs_pos)-60} more changed bytes)")


if __name__ == "__main__":
    main()
