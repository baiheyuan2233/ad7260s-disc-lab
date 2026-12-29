import re
txt = open(r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research\cf_all_subs.txt", encoding="utf-8", errors="ignore").read()
want = {
    "FUN_ram_00088f1a": "0x10", "FUN_ram_00088ece": "0x11",
    "FUN_ram_00088b5a": "0x17", "FUN_ram_00088b0e": "0x18",
    "FUN_ram_0008890a": "0x30", "FUN_ram_000888d0": "0x32",
    "FUN_ram_00088866": "0x40", "FUN_ram_0008881e": "0x41",
    "FUN_ram_0008587a": "0xEE", "FUN_ram_000856ca": "0xEF",
    "FUN_ram_0008568c": "0xF0", "FUN_ram_00084e54": "0xF8",
    "FUN_ram_00083d5c": "0xFE"
}
blocks = re.split(r'\n--- (FUN_ram_[0-9a-f]+) @ ram:([0-9a-f]+) ---\n', txt)
for i in range(1, len(blocks), 3):
    fn, addr, body = blocks[i], blocks[i+1], blocks[i+2]
    if fn in want:
        print(f"\n================ cdb[9]={want[fn]} ({fn} @ 0x{addr}) ================")
        print(body[:1100])
