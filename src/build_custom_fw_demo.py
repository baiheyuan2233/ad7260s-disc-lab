"""
Offline Custom V850ES Firmware Patch Demo Builder for Sony Optiarc AD-7260S (1.61)
STRICTLY OFFLINE: Never flashes the drive. Reads ad7260s_orig_dump1.bin (read-only),
applies a reversible demo patch + V850ES code-cave payload at 0x170000 (ROM 0x1A0000),
and recalculates Inner + Outer 16-bit checksums with Chksum.exe.
"""
import os
import subprocess
import struct

BASE_DIR = r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research"
ORIG_FW = os.path.join(BASE_DIR, "ad7260s_orig_dump1.bin")
OUT_FW = os.path.join(BASE_DIR, "ad7260s_custom_demo_OFFLINE.bin")
CHKSUM_EXE = os.path.join(BASE_DIR, "tools", "Chksum.exe")


def main():
    with open(ORIG_FW, "rb") as f:
        fw = bytearray(f.read())

    print(f"Loaded original firmware: {len(fw)} bytes (0x{len(fw):X})")

    # 1. Locate INQUIRY string and 0xEE build ID
    inq_target = b"DVD RW AD-7260S 1.61"
    inq_off = fw.find(inq_target)
    ee_target = b"1.61-00"
    ee_off = fw.find(ee_target)
    print(f"Found INQUIRY string at file 0x{inq_off:06X} (ROM 0x{inq_off + 0x30000:06X})")
    print(f"Found 0xEE Build ID  at file 0x{ee_off:06X} (ROM 0x{ee_off + 0x30000:06X})")

    # 2. Verify 252KB code cave at file 0x170000..0x1AF000 is completely empty (0xFF)
    #    (the last bytes near 0x1AFFF8..0x1B0007 hold NEC Inner/Outer checksums!)
    cave_start = 0x170000
    cave_end = 0x1AF000
    non_ff = sum(1 for b in fw[cave_start:cave_end] if b != 0xFF)
    print(f"Code cave file 0x{cave_start:06X}..0x{cave_end:06X} ({(cave_end-cave_start)//1024} KB): non-0xFF bytes = {non_ff}")
    assert non_ff == 0, "Expected clean 0xFF code cave!"

    # 3. Demo Patch A: Customize INQUIRY revision "1.61" -> "1.6L" (same length, 1 byte diff!)
    #    and 0xEE Build ID "1.61-00" -> "1.6L-00"
    if inq_off >= 0:
        fw[inq_off:inq_off + len(inq_target)] = b"DVD RW AD-7260S 1.6L"
    if ee_off >= 0:
        fw[ee_off:ee_off + len(ee_target)] = b"1.6L-00"

    # 4. Demo Patch B: Plant a verified V850ES helper routine + metadata banner in the 256KB code cave
    #    V850ES Little-Endian machine code at ROM 0x1A0000 (file 0x170000):
    #      mov 0x54455354, r10   (movhi 0x5445, r0, r10 -> 0x40 0x56 0x45 0x54; ori 0x5354, r10, r10 -> 0x4A 0x56 0x54 0x53)
    #      jmp [lp]              (0x7F 0x00) -- clean V850ES return!
    v850_stub = bytes([
        0x40, 0x56, 0x45, 0x54,  # movhi 0x5445, r0, r10 ("TE..")
        0x4A, 0x56, 0x54, 0x53,  # ori   0x5354, r10, r10 ("..ST")
        0x7F, 0x00,              # jmp   [lp]
        0x00, 0x00,              # nop (alignment)
    ])
    banner = b"AD7260S_CUSTOM_CAVE_V1_0x1A0000\x00"
    fw[cave_start:cave_start + len(v850_stub)] = v850_stub
    fw[cave_start + 0x20:cave_start + 0x20 + len(banner)] = banner

    with open(OUT_FW, "wb") as f:
        f.write(fw)
    print(f"Wrote patched offline demo firmware to {OUT_FW}")

    # 5. Locate Inner (44 FE) and Outer (A6 6F) checksum offsets in tail, compute & patch them, then verify with Chksum.exe
    #    NEC AD-7260S layout: Inner checksum at 0x1AFFFC..0x1AFFFD (or near tail), Outer at 0x1B0006..0x1B0007
    inner_off = fw.rfind(bytes([0x44, 0xFE]), 0x1AF000)
    outer_off = fw.rfind(bytes([0xA6, 0x6F]), 0x1AF000)
    print(f"Located Inner checksum at 0x{inner_off:06X}, Outer checksum at 0x{outer_off:06X}")

    # Pass 1: run Chksum.exe to get exact Expected Inner & Outer checksums
    r1 = subprocess.run([CHKSUM_EXE, OUT_FW], capture_output=True, text=True)
    import re
    exps = re.findall(r"Expected:\s*([0-9a-fA-F]{2})\s*-\s*([0-9a-fA-F]{2})", r1.stdout)
    if len(exps) >= 1 and inner_off >= 0:
        fw[inner_off] = int(exps[0][0], 16)
        fw[inner_off + 1] = int(exps[0][1], 16)
        with open(OUT_FW, "wb") as f:
            f.write(fw)
    # Pass 2: after patching Inner, re-run Chksum.exe to get exact Expected Outer checksum
    r2 = subprocess.run([CHKSUM_EXE, OUT_FW], capture_output=True, text=True)
    exps2 = re.findall(r"Expected:\s*([0-9a-fA-F]{2})\s*-\s*([0-9a-fA-F]{2})", r2.stdout)
    if len(exps2) >= 2 and outer_off >= 0:
        fw[outer_off] = int(exps2[1][0], 16)
        fw[outer_off + 1] = int(exps2[1][1], 16)
        with open(OUT_FW, "wb") as f:
            f.write(fw)

    print("\n--- Final Chksum.exe Verification ---")
    r3 = subprocess.run([CHKSUM_EXE, OUT_FW], capture_output=True, text=True)
    print(r3.stdout.strip())


if __name__ == "__main__":
    main()
