import struct
data = open(r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research\ad7260s_orig_dump1.bin", "rb").read()
BASE = 0x030000

for target in [0x0013400E, 0x00133E1C, 0x00133FE0]:
    needle = struct.pack("<I", target)
    pos = 0
    while True:
        idx = data.find(needle, pos)
        if idx == -1: break
        print(f"Found 0x{target:08X} at file 0x{idx:06X} (mem 0x{BASE+idx:06X})")
        start = max(0, idx - 32)
        for o in range(start, min(len(data), idx + 48), 4):
            v = struct.unpack_from("<I", data, o)[0]
            mark = f" <--- 0x{target:08X}" if o == idx else ""
            print(f"  file 0x{o:06X} (mem 0x{BASE+o:06X}): 0x{v:08X}{mark}")
        pos = idx + 1
