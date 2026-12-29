import struct
from collections import Counter

data = open(r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research\ad7260s_orig_dump1.bin", "rb").read()
BASE = 0x030000

# Search for 256-entry pointer table where standard SCSI opcodes are non-default AND known invalid opcodes (like 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F) ARE default!
for off in range(0, len(data) - 1024, 4):
    ptrs = struct.unpack_from("<256I", data, off)
    if sum(1 for p in ptrs if 0x030000 <= p < 0x1A0000 and (p & 1) == 0) < 254:
        continue
    common_h, cnt = Counter(ptrs).most_common(1)[0]
    if cnt < 120:
        continue
    # Standard MMC opcodes must be active: 0x00(TUR), 0x03(REQ SENSE), 0x12(INQUIRY), 0x1B(START/STOP), 0x25(READ CAP), 0x28(READ10), 0x2A(WRITE10), 0x43(READ TOC), 0x51(READ DISC INFO), 0x52(READ TRACK INFO), 0x5A(MODE SENSE 10), 0xCB(NEC)
    must_active = [0x00, 0x03, 0x12, 0x1B, 0x25, 0x28, 0x2A, 0x43, 0x51, 0x52, 0x5A, 0xCB]
    # Unused opcodes: 0x01, 0x02, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F
    must_inactive = [0x02, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F]
    score_a = sum(1 for op in must_active if ptrs[op] != common_h)
    score_i = sum(1 for op in must_inactive if ptrs[op] == common_h)
    if score_a >= 10 and score_i >= 10:
        print(f"MATCH! file=0x{off:06X} (mem=0x{BASE+off:06X}) score_active={score_a}/12 score_inactive={score_i}/12 default=0x{common_h:06X} ({cnt})")
        for op in range(256):
            if ptrs[op] != common_h:
                print(f"  0x{op:02X} -> mem 0x{ptrs[op]:06X} (file 0x{ptrs[op]-BASE:06X})")
