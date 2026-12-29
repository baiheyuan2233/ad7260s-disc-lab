import struct
from ad7260s_ctl import AD7260S

ep = 0x82A0
START_LBA = 105000

with AD7260S("E") as drv:
    st, sense, mp = drv.scsi([0x5A, 0, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
    page = bytearray(mp[8:])
    page[0] &= 0x3F
    page[2] = 0x40 | 0x10 | 0x01  # BUFE=1, TestWrite=1, TAO
    page[3] = 0x00
    page[4] = 0x00                # Raw 2352 Audio
    page[8] = 0x00
    ms_data = bytes(8) + bytes(page)
    drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms_data)>>8)&0xFF, len(ms_data)&0xFF, 0], data_out=ms_data)

    orig_5d7 = drv.read_sfr8(ep + 0x5D7)
    drv.write_sfr8(ep + 0x5D7, orig_5d7 & ~0x06)

    chunk = b"\x00" * (2352 * 16)
    cdb = [0x2A, 0, (START_LBA>>24)&0xFF, (START_LBA>>16)&0xFF, (START_LBA>>8)&0xFF, START_LBA&0xFF, 0, 0, 16, 0]
    stw, sensew, _ = drv.scsi(cdb, data_out=chunk, timeout=25)
    v808 = struct.unpack("<i", drv.read_sfr_block(ep + 0x808, 4))[0]
    v7e8 = struct.unpack("<i", drv.read_sfr_block(ep + 0x7E8, 4))[0]
    v7ec = struct.unpack("<i", drv.read_sfr_block(ep + 0x7EC, 4))[0]
    vba9 = drv.read_sfr8(ep + 0xBA9)
    print(f"After 1st SIM WRITE(10) LBA={START_LBA}: st={stw}, ep+0x808={v808}, ep+0x7E8={v7e8}, ep+0x7EC={v7ec}, ep+0xBA9=0x{vba9:02X}")

    # Now try 2nd, 3rd, 4th chunk using whatever ep+0x808 expects!
    for step in range(3):
        lba = struct.unpack("<i", drv.read_sfr_block(ep + 0x808, 4))[0]
        cdb2 = [0x2A, 0, (lba>>24)&0xFF, (lba>>16)&0xFF, (lba>>8)&0xFF, lba&0xFF, 0, 0, 16, 0]
        stw2, sensew2, _ = drv.scsi(cdb2, data_out=chunk, timeout=25)
        print(f"  Step {step+2} WRITE(10) at expected LBA={lba}: st={stw2}, sense={[hex(x) for x in sensew2]}")
        if stw2 != 0: break

    sts, senses, _ = drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0], timeout=30)
    print(f"SYNC CACHE: st={sts}, sense={[hex(x) for x in senses]}")
    drv.write_sfr8(ep + 0x5D7, orig_5d7)
