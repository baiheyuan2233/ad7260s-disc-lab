import struct, time
from ad7260s_ctl import AD7260S

ep = 0x82A0
START_LBA = 105000

with AD7260S("E") as drv:
    # 1. Set Mode Page 0x05: BUFE=1, TestWrite=1, WriteType=1 (TAO), TrackMode=0 (Audio), DataBlockType=0 (Raw 2352 Audio)
    st, sense, mp = drv.scsi([0x5A, 0, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
    page = bytearray(mp[8:])
    page[0] &= 0x3F
    page[2] = 0x40 | 0x10 | 0x01
    page[3] = 0x00
    page[4] = 0x00
    page[8] = 0x00
    ms_data = bytes(8) + bytes(page)
    st2, sense2, _ = drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms_data)>>8)&0xFF, len(ms_data)&0xFF, 0], data_out=ms_data)
    print(f"MODE SELECT(10) TAO + Raw Audio + TestWrite=1: st={st2}, sense={[hex(x) for x in sense2]}")

    # 2. Set ep+0x808 = START_LBA (4-byte LE) and ep+0xBA9 |= 1 (bypass all disc/track checks -> straight to FUN_000a0b00 -> FUN_0012c1e2!)
    orig_ba9 = drv.read_sfr8(ep + 0xBA9)
    orig_808 = drv.read_sfr_block(ep + 0x808, 4)
    lba_bytes = struct.pack("<I", START_LBA)
    for i, b in enumerate(lba_bytes):
        drv.write_sfr8(ep + 0x808 + i, b)
    drv.write_sfr8(ep + 0xBA9, orig_ba9 | 1)

    # 3. Write 4 x 16 = 64 sectors in Simulation Mode (TestWrite=1)
    chunk = b"\x00" * (2352 * 16)
    for i in range(4):
        lba = START_LBA + i * 16
        cdb = [0x2A, 0, (lba>>24)&0xFF, (lba>>16)&0xFF, (lba>>8)&0xFF, lba&0xFF, 0, 0, 16, 0]
        stw, sensew, _ = drv.scsi(cdb, data_out=chunk, timeout=20)
        print(f"  SIM WRITE(10) LBA={lba} (16 sec): st={stw}, sense={[hex(x) for x in sensew]}")
        if stw != 0:
            break

    # 4. Flush cache (in TestWrite=1, no dye is burned!)
    sts, senses, _ = drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0], timeout=30)
    print(f"  SYNCHRONIZE CACHE (0x35): st={sts}, sense={[hex(x) for x in senses]}")
    for _ in range(10):
        st_t, sense_t, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
        if st_t == 0: break
        time.sleep(0.5)
    print(f"  Final TUR: st={st_t}, sense={[hex(x) for x in sense_t]}")
