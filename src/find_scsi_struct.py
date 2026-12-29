import struct

data = open(r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research\ad7260s_orig_dump1.bin", "rb").read()
BASE = 0x030000

# Pattern 1: struct array with stride S in [4, 6, 8, 12, 16] containing sorted opcodes [0x00, 0x03, 0x12, ..., 0x28, 0x2A, ...]
print("=== Checking struct-array SCSI opcode tables (stride 4..20) ===")
for stride in [4, 6, 8, 10, 12, 16, 20]:
    for off in range(0, len(data) - stride * 20, 2):
        # Quick check: look for 0x00 followed by 0x03 at +stride, or 0x51, 0x52, 0x53, 0x54
        if data[off] == 0x51 and data[off+stride] == 0x52 and data[off+2*stride] == 0x53 and data[off+3*stride] == 0x54:
            # Verify surrounding entries are strictly increasing opcodes
            ops = [data[off + k*stride] for k in range(-5, 10) if 0 <= off + k*stride < len(data)]
            if all(ops[i] < ops[i+1] for i in range(len(ops)-1)):
                print(f"FOUND STRIDE={stride} near file 0x{off:06X} (mem 0x{BASE+off:06X}): ops={[hex(x) for x in ops]}")
                # Walk backwards to start and forwards to end
                s = off
                while s >= stride and data[s-stride] < data[s]:
                    s -= stride
                e = off
                while e + stride < len(data) and data[e+stride] > data[e]:
                    e += stride
                cnt = (e - s)//stride + 1
                print(f"  Full table: file 0x{s:06X}..0x{e:06X} ({cnt} entries)")
                for k in range(cnt):
                    rec = data[s+k*stride : s+(k+1)*stride]
                    op = rec[0]
                    if op >= 0xC0 or op in (0x00,0x12,0x28,0x2A,0x51,0x52,0x54,0x5B):
                        print(f"    op=0x{op:02X} raw={rec.hex()}")

# Pattern 2: 256-byte lookup table mapping opcode -> small index (0..120), where unused opcodes = 0 or 0xFF
print("\n=== Checking 256-byte opcode->index tables ===")
must_active = [0x00, 0x03, 0x12, 0x1B, 0x25, 0x28, 0x2A, 0x43, 0x46, 0x4A, 0x51, 0x52, 0x5A, 0xCB]
must_inactive = [0x02, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F]
from collections import Counter
for off in range(0, len(data) - 256):
    tbl = data[off:off+256]
    # quick filter on 0x05..0x0F all equal
    inv = tbl[0x07]
    if tbl[0x08] != inv or tbl[0x09] != inv or tbl[0x0A] != inv or tbl[0x0B] != inv or tbl[0x0C] != inv:
        continue
    if tbl[0x12] == inv or tbl[0x28] == inv or tbl[0x2A] == inv or tbl[0x51] == inv or tbl[0xCB] == inv:
        continue
    score_a = sum(1 for op in must_active if tbl[op] != inv)
    score_i = sum(1 for op in must_inactive if tbl[op] == inv)
    if score_a >= 12 and score_i >= 11:
        uniq = len(set(tbl))
        if 20 <= uniq <= 120:
            print(f"FOUND 256-BYTE INDEX TABLE! file=0x{off:06X} (mem=0x{BASE+off:06X}) inv=0x{inv:02X} uniq={uniq} score={score_a}/14")
            active = [(op, tbl[op]) for op in range(256) if tbl[op] != inv]
            print(f"  Active ({len(active)}): " + ", ".join(f"0x{op:02X}:{idx}" for op, idx in active))
