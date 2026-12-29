import re
txt = open(r"<USER_HOME>\.gemini\antigravity\scratch\ad7260s-research\cf_all_subs.txt", encoding="utf-8", errors="ignore").read()
disp = txt.split("=== Found")[0]
op_map = {}
for m in re.finditer(r'bVar1 == (0x[0-9a-f]+|\d+)\)\s*\{\s*FUN_ram_([0-9a-f]+)', disp):
    op_map["FUN_ram_" + m.group(2)] = int(m.group(1), 0)

blocks = re.split(r'\n--- (FUN_ram_[0-9a-f]+) @ ram:([0-9a-f]+) ---\n', txt)
rows = []
for i in range(1, len(blocks), 3):
    fn, addr, body = blocks[i], blocks[i+1], blocks[i+2]
    op = op_map.get(fn, -1)
    task = re.findall(r'0x15b2\)\s*=\s*([^;]+)', body)
    dlen = re.findall(r'0x3e\)\s*=\s*([^;]+)', body)
    hw = re.findall(r'unaff_ep \+ -0x[0-9a-f]+', body)
    calls = sorted(set(re.findall(r'FUN_ram_([0-9a-f]+)', body)))
    calls = [c for c in calls if c not in ('0014ea1e','0014ea2e','0014e88a','0014ed7c','0014b8e2')]
    rows.append((op, fn, task[:2], dlen[:2], len(hw), calls[:5]))

for op, fn, task, dlen, hw, calls in sorted(rows, key=lambda x: x[0]):
    op_str = f"0x{op:02X}" if op >= 0 else "????"
    print(f"cdb[9]={op_str} ({fn}): task={task} retlen={dlen} hw={hw} calls={calls}")
