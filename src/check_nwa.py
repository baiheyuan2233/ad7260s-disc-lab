import struct
from ad7260s_laser_lab import AD7260SLab

with AD7260SLab("E") as drv:
    st, sense, di = drv.scsi([0x51, 0, 0, 0, 0, 0, 0, 0, 34, 0], data_in_len=34)
    print(f"READ DISC INFO: st={st} disc_stat={di[2]&3} last_trk_in_last_sess={di[6]} raw[:12]={list(di[:12])}")
    for t in [1, 2, 0xFF]:
        st, sense, d = drv.scsi([0x52, 0x01, 0, 0, 0, t, 0, 0, 36, 0], data_in_len=36)
        if st == 0 and len(d) >= 16:
            start = struct.unpack(">I", d[8:12])[0]
            nwa = struct.unpack(">I", d[12:16])[0]
            free = struct.unpack(">I", d[16:20])[0]
            print(f"  Track {t:3d}: trk_num={d[2]} blank={(d[6]>>6)&1} nwa_v={d[7]&1} start={start} nwa={nwa} free={free}")
        else:
            print(f"  Track {t:3d}: st={st} sense={[hex(x) for x in sense]}")
    ep808 = struct.unpack("<I", bytes(drv.read_sfr8(0x82A0 + 0x808 + i) for i in range(4)))[0]
    print(f"  RAM ep+0x808 = {ep808}")
