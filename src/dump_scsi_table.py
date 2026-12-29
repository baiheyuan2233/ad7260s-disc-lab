import struct
from collections import Counter

data = open(r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research\ad7260s_orig_dump1.bin", "rb").read()
BASE = 0x030000
TBL = 0x04D9A2

entries = []
for op in range(256):
    off = TBL + op * 6
    handler, flags = struct.unpack_from("<IH", data, off)
    entries.append((op, handler, flags))

common_h, cnt = Counter(h for _, h, _ in entries).most_common(1)[0]
print(f"Table at file 0x{TBL:06X} (mem 0x{BASE+TBL:06X}) | Invalid/Default handler = 0x{common_h:08X} ({cnt} opcodes)\n")

names = {
    0x00: "TEST UNIT READY", 0x03: "REQUEST SENSE", 0x12: "INQUIRY", 0x1B: "START STOP UNIT",
    0x1E: "PREVENT ALLOW MEDIUM REMOVAL", 0x23: "READ FORMAT CAPACITIES", 0x25: "READ CAPACITY",
    0x28: "READ(10)", 0x2A: "WRITE(10)", 0x2B: "SEEK(10)", 0x2E: "WRITE AND VERIFY(10)",
    0x2F: "VERIFY(10)", 0x35: "SYNCHRONIZE CACHE", 0x3B: "WRITE BUFFER", 0x3C: "READ BUFFER",
    0x43: "READ TOC/PMA/ATIP", 0x46: "GET CONFIGURATION", 0x4A: "GET EVENT STATUS",
    0x51: "READ DISC INFORMATION", 0x52: "READ TRACK INFORMATION", 0x53: "RESERVE TRACK",
    0x54: "SEND OPC INFORMATION", 0x55: "MODE SELECT(10)", 0x5A: "MODE SENSE(10)",
    0x5B: "CLOSE TRACK/SESSION", 0x5C: "READ BUFFER CAPACITY", 0x5D: "SEND CUE SHEET",
    0xA1: "BLANK", 0xA8: "READ(12)", 0xAA: "WRITE(12)", 0xAD: "READ DVD STRUCTURE",
    0xB6: "SET STREAMING", 0xBB: "SET CD SPEED", 0xBD: "MECHANISM STATUS", 0xBE: "READ CD",
    0xC9: "NEC VENDOR (Read/Version?)", 0xCB: "NEC VENDOR (RAM/Flash)", 0xCC: "NEC VENDOR (Unlock/Region)",
    0xCD: "NEC VENDOR (Flash/Calib?)", 0xCF: "NEC VENDOR (Boot/SafeMode?)",
    0xF9: "NEC VENDOR (EEPROM/Calib)", 0xFA: "NEC VENDOR (Flash/Calib)"
}

print("=== ALL ACTIVE SCSI OPCODES ===")
vendor_ops = []
for op, h, fl in entries:
    if h != common_h:
        nm = names.get(op, "*** VENDOR-SPECIFIC ***" if op >= 0xC0 else "")
        print(f"  0x{op:02X} -> handler=0x{h:08X}  flags=0x{fl:04X}  {nm}")
        if op >= 0xC0:
            vendor_ops.append((op, h, fl))

print(f"\nTotal active opcodes: {sum(1 for _,h,_ in entries if h != common_h)}, Vendor (0xC0-0xFF): {len(vendor_ops)}")
