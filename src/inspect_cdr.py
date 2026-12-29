import struct
from ad7260s_ctl import AD7260S

with AD7260S("E") as drv:
    # 1. READ CAPACITY (0x25)
    st, sense, cap = drv.scsi([0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0], data_in_len=8)
    if st == 0 and len(cap) == 8:
        last_lba, blk_sz = struct.unpack(">II", cap)
        print(f"READ CAPACITY: last_lba={last_lba} ({last_lba*2048/1048576:.2f} MB), block_size={blk_sz}")
    else:
        print(f"READ CAPACITY failed: st={st} sense={sense}")

    # 2. READ DISC INFO (0x51)
    st, sense, di = drv.scsi([0x51, 0, 0, 0, 0, 0, 0, 0, 34, 0], data_in_len=34)
    if st == 0:
        disc_stat = di[2] & 3
        sess_stat = (di[2] >> 2) & 3
        erasable = (di[2] >> 4) & 1
        print(f"READ DISC INFO: disc_status={disc_stat}, last_session_status={sess_stat}, erasable={erasable}, sessions={di[4]}, first_trk={di[3]}, last_trk={di[6]}")
        print(f"  Lead-in start (MSF): {di[17]:02d}:{di[18]:02d}:{di[19]:02d} | Last possible lead-out (MSF): {di[21]:02d}:{di[22]:02d}:{di[23]:02d}")
        m, s, f = di[21], di[22], di[23]
        if m > 0:
            max_sec = (m * 60 + s) * 75 + f - 150
            print(f"  ==> Physical CD-R max capacity from DiscInfo: {max_sec} sectors ({max_sec*2048/1048576:.2f} MB)")

    # 3. READ TOC (0x43, format 0, LBA mode)
    st, sense, toc = drv.scsi([0x43, 0, 0, 0, 0, 0, 0, 0x01, 0x00, 0], data_in_len=256)
    if st == 0:
        tlen = struct.unpack(">H", toc[:2])[0] + 2
        print(f"READ TOC (len={tlen}): first_trk={toc[2]}, last_trk={toc[3]}")
        for off in range(4, min(tlen, len(toc)) - 7, 8):
            adr_ctrl, trk, addr = toc[off+1], toc[off+2], struct.unpack(">I", toc[off+4:off+8])[0]
            nm = "LEAD-OUT (0xAA)" if trk == 0xAA else f"Track {trk:2d}"
            print(f"  {nm:16s}: start_lba={addr:7d} (0x{addr:06X}) ctrl=0x{adr_ctrl:02X}")

    # 4. READ ATIP (0x43, format 4)
    st, sense, atip = drv.scsi([0x43, 0, 4, 0, 0, 0, 0, 0x00, 0x20, 0], data_in_len=32)
    if st == 0 and len(atip) >= 16:
        print(f"READ ATIP raw: {atip[:20].hex()}")
        m1, s1, f1 = atip[8], atip[9], atip[10]
        m2, s2, f2 = atip[12], atip[13], atip[14]
        max_atip = (m2 * 60 + s2) * 75 + f2 - 150
        print(f"  ATIP Lead-in={m1:02d}:{s1:02d}:{f1:02d}, Last Possible Lead-out={m2:02d}:{s2:02d}:{f2:02d} (~{max_atip} sectors / {max_atip*2048/1048576:.2f} MB)")
