import struct

data = open(r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research\ad7260s_orig_dump1.bin", "rb").read()
BASE = 0x030000

print("=== Header & V850 Vector Table (0x000 - 0x080) ===")
for off in range(0, 0x80, 4):
    w = struct.unpack_from("<I", data, off)[0]
    hw0, hw1 = struct.unpack_from("<HH", data, off)
    # V850 jr disp22: hw0 = 0x0780 | (disp22_hi6), hw1 = disp22_lo16 (bit0=0)
    desc = ""
    if (hw0 & 0xFFC0) == 0x0780:
        disp = ((hw0 & 0x3F) << 16) | hw1
        if disp & 0x200000: disp -= 0x400000
        target = BASE + off + disp
        desc = f"V850 jr -> 0x{target:06X} (file 0x{target-BASE:06X})"
    print(f"  0x{off:04X} (mem 0x{BASE+off:06X}): {w:08X}  {desc}")

print("\n=== Searching for SCSI 256-entry Opcode Dispatch Tables (32-bit pointers into 0x030000..0x1A0000) ===")
# Look for contiguous arrays of 32-bit pointers in [0x030000, 0x1A0000]
# A 256-entry SCSI dispatch table has 256 * 4 = 1024 bytes, where almost all entries point to code in [0x030000, 0x1A0000]
# and many unused opcodes point to the same "invalid command" handler!
candidates = []
for off in range(0, len(data) - 1024, 4):
    ptrs = struct.unpack_from("<256I", data, off)
    valid = sum(1 for p in ptrs if 0x030000 <= p < 0x1A0000 and (p & 1) == 0)
    if valid >= 250:
        uniq = len(set(ptrs))
        if 20 <= uniq <= 120:
            # Check standard opcodes: 0x00 (TUR), 0x12 (INQUIRY), 0x28 (READ10), 0x2A (WRITE10), 0xCB (NEC RAM)
            # Find most common handler (invalid opcode handler)
            from collections import Counter
            common_h, common_cnt = Counter(ptrs).most_common(1)[0]
            if common_cnt >= 100 and ptrs[0x12] != common_h and ptrs[0x28] != common_h:
                candidates.append((off, uniq, common_h, common_cnt, ptrs))

print(f"Found {len(candidates)} SCSI 256-opcode dispatch table candidate(s)!")
for off, uniq, common_h, common_cnt, ptrs in candidates[:5]:
    print(f"\n[TABLE] file=0x{off:06X} (mem=0x{BASE+off:06X}) | unique_handlers={uniq} | default_invalid=0x{common_h:06X} ({common_cnt} opcodes)")
    active = [(op, p) for op, p in enumerate(ptrs) if p != common_h]
    print(f"  Active opcodes ({len(active)}):")
    for op, p in active:
        tag = ""
        if op == 0x00: tag = "TEST UNIT READY"
        elif op == 0x12: tag = "INQUIRY"
        elif op == 0x28: tag = "READ(10)"
        elif op == 0x2A: tag = "WRITE(10)"
        elif op == 0x51: tag = "READ DISC INFO"
        elif op == 0x52: tag = "READ TRACK INFO"
        elif op == 0x54: tag = "SEND OPC INFO"
        elif op == 0x5B: tag = "CLOSE TRACK/SESSION"
        elif op == 0xCB: tag = "NEC VENDOR 0xCB (RAM/FLASH)"
        elif op >= 0xC0: tag = "*** VENDOR-SPECIFIC ***"
        print(f"    0x{op:02X} -> 0x{p:06X} (file 0x{p-BASE:06X}) {tag}")
