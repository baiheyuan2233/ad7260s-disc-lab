import time
from ad7260s_ctl import AD7260S

ep = 0x82A0
START_LBA = 105000

with AD7260S("E") as drv:
    # 1. Mode Select(10): TAO + Raw Audio 2352 + TestWrite=1 (SIMULATION ONLY)
    st, sense, mp = drv.scsi([0x5A, 0, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
    page = bytearray(mp[8:])
    page[0] &= 0x3F
    page[2] = 0x40 | 0x10 | 0x01  # BUFE=1, TestWrite=1, WriteType=1 (TAO)
    page[3] = 0x00                # TrackMode=0 (Audio)
    page[4] = 0x00                # DataBlockType=0 (Raw 2352 Audio, unscrambled)
    page[8] = 0x00                # SessionFormat=0 (CD-DA)
    ms_data = bytes(8) + bytes(page)
    st2, sense2, _ = drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms_data)>>8)&0xFF, len(ms_data)&0xFF, 0], data_out=ms_data)
    print(f"MODE SELECT(10) TAO + Raw Audio + TestWrite=1: st={st2}, sense={[hex(x) for x in sense2]}")

    # 2. ONE BYTE RAM PATCH: ep+0x5D7 -> 0x90 (status=0 = Empty!)
    orig_5d7 = drv.read_sfr8(ep + 0x5D7)
    drv.write_sfr8(ep + 0x5D7, orig_5d7 & ~0x06)
    print(f"Patched ep+0x5D7: 0x{orig_5d7:02X} -> 0x{drv.read_sfr8(ep+0x5D7):02X}")

    # 3. Write 4 x 16 = 64 sectors at LBA 105000 in Simulation Mode!
    chunk = b"\x00" * (2352 * 16)
    for i in range(4):
        lba = START_LBA + i * 16
        cdb = [0x2A, 0, (lba>>24)&0xFF, (lba>>16)&0xFF, (lba>>8)&0xFF, lba&0xFF, 0, 0, 16, 0]
        stw, sensew, _ = drv.scsi(cdb, data_out=chunk, timeout=25)
        print(f"  SIM WRITE(10) LBA={lba} (16 sec): st={stw}, sense={[hex(x) for x in sensew]}")
        if stw != 0:
            break

    # 4. Flush cache (in TestWrite=1, laser stays at read/sim power!)
    sts, senses, _ = drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0], timeout=30)
    print(f"  SYNCHRONIZE CACHE (0x35): st={sts}, sense={[hex(x) for x in senses]}")
    for _ in range(15):
        stt, senset, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
        if stt == 0: break
        time.sleep(0.5)
    print(f"  Final TUR: st={stt}, sense={[hex(x) for x in senset]}")

    # Restore ep+0x5D7
    drv.write_sfr8(ep + 0x5D7, orig_5d7)
