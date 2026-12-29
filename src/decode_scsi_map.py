import struct

data = open(r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research\ad7260s_orig_dump1.bin", "rb").read()
BASE = 0x030000

IDX_TBL = 0x04DC38
HND_TBL = 0x04DD38

# Verify IDX_TBL[0xCB] and IDX_TBL[0xCC]
print(f"IDX_TBL[0xCB] = 0x{data[IDX_TBL+0xCB]:02X} (expected 0x32)")
print(f"IDX_TBL[0xCC] = 0x{data[IDX_TBL+0xCC]:02X} (expected 0x33)")

# If slightly offset, search around 0x04DC00..0x04DD00 for where [0xCB]==0x32 and [0xCC]==0x33
for cand in range(0x04DB00, 0x04DD38):
    if data[cand + 0xCB] == 0x32 and data[cand + 0xCC] == 0x33:
        print(f"EXACT IDX_TBL FOUND at file 0x{cand:06X} (mem 0x{BASE+cand:06X})!")
        IDX_TBL = cand
        break

names = {
    0x00: "TEST UNIT READY", 0x03: "REQUEST SENSE", 0x12: "INQUIRY", 0x1B: "START STOP UNIT",
    0x1E: "PREVENT ALLOW MEDIUM REMOVAL", 0x23: "READ FORMAT CAPACITIES", 0x25: "READ CAPACITY",
    0x28: "READ(10)", 0x2A: "WRITE(10)", 0x2B: "SEEK(10)", 0x2E: "WRITE AND VERIFY(10)",
    0x2F: "VERIFY(10)", 0x35: "SYNCHRONIZE CACHE", 0x3B: "WRITE BUFFER", 0x3C: "READ BUFFER",
    0x43: "READ TOC/PMA/ATIP", 0x46: "GET CONFIGURATION", 0x4A: "GET EVENT STATUS",
    0x51: "READ DISC INFORMATION", 0x52: "READ TRACK INFORMATION", 0x53: "RESERVE TRACK",
    0x54: "SEND OPC INFORMATION", 0x55: "MODE SELECT(10)", 0x5A: "MODE SENSE(10)",
    0x5B: "CLOSE TRACK/SESSION", 0x5C: "READ BUFFER CAPACITY", 0x5D: "SEND CUE SHEET",
    0xA1: "BLANK", 0xA3: "SEND KEY", 0xA4: "REPORT KEY", 0xA8: "READ(12)", 0xAA: "WRITE(12)",
    0xAC: "GET PERFORMANCE", 0xAD: "READ DVD STRUCTURE", 0xB6: "SET STREAMING",
    0xBB: "SET CD SPEED", 0xBD: "MECHANISM STATUS", 0xBE: "READ CD", 0xBF: "SEND DVD STRUCTURE"
}

print("\n=== COMPLETE AD-7260S 1.61 SCSI OPCODE MAP ===")
vendor_list = []
for op in range(256):
    idx = data[IDX_TBL + op]
    if idx != 0:
        h, fl = struct.unpack_from("<IH", data, HND_TBL + idx * 6)
        nm = names.get(op, "*** NEC VENDOR ***" if op >= 0xC0 else "")
        ram_tag = " [RAM!]" if (0x00200000 <= h < 0x00400000) else ""
        print(f"  0x{op:02X} (idx=0x{idx:02X}) -> 0x{h:08X}{ram_tag}  flags=0x{fl:04X}  {nm}")
        if op >= 0xC0:
            vendor_list.append((op, idx, h, fl))
