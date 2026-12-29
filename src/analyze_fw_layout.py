import re, struct

data = open(r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research\ad7260s_orig_dump1.bin", "rb").read()
print(f"Total size: {len(data)} (0x{len(data):X})")
print("First 64 bytes:", data[:64].hex())
print("Last 64 bytes:", data[-64:].hex())
print("Trailer ASCII:", repr(data[-16:]))

# Entropy / non-FF regions by 64KB block
print("\n=== 64KB Block Map ===")
for off in range(0, len(data), 0x10000):
    blk = data[off:off+0x10000]
    ff_ratio = blk.count(0xFF) / len(blk)
    zero_ratio = blk.count(0x00) / len(blk)
    uniq = len(set(blk))
    # check interesting strings in this block
    strs = [m.group().decode('ascii', 'ignore') for m in re.finditer(rb'[A-Za-z0-9_\-\./ ]{6,40}', blk)]
    sample = ", ".join(strs[:4])
    print(f"0x{off:06X}-0x{off+len(blk):06X}: uniq={uniq:3d} FF={ff_ratio*100:5.1f}% 00={zero_ratio*100:5.1f}% | {sample[:90]}")

# Interesting keywords
print("\n=== Key Strings ===")
for kw in [b"AD-7260", b"SONY", b"Optiarc", b"G265", b"1.61", b"NEC", b"OPC", b"WLD", b"RLD", b"LASER", b"SERVO", b"LEAD", b"MCC", b"MKM", b"TYG", b"CMC", b"RICOH", b"VERBATIM", b"DEBUG", b"TEST", b"CALIB"]:
    hits = [m.start() for m in re.finditer(re.escape(kw), data, re.IGNORECASE)]
    if hits:
        print(f"  {kw.decode():10s}: {len(hits):3d} hits, first 5: {[hex(x) for x in hits[:5]]}")
