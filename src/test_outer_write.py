import struct
from ad7260s_ctl import AD7260S

ep = 0x82A0
START_LBA = 100000

with AD7260S("E") as drv:
    # 1. Read current Mode Page 0x05 (Write Parameters) via MODE SENSE(10)
    st, sense, mp = drv.scsi([0x5A, 0, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
    print(f"MODE SENSE(10) Page 0x05: st={st}, sense={[hex(x) for x in sense]}, len={len(mp)}")
    if st == 0 and len(mp) >= 20:
        print("  Raw page 0x05:", mp[:32].hex())

    # 2. Save original ep+0x5D7 and set to 0x90 (Empty) or 0x92 (Incomplete)
    orig_5d7 = drv.read_sfr8(ep + 0x5D7)
    orig_5d5 = drv.read_sfr8(ep + 0x5D5)
    print(f"Original RAM: ep+0x5D5=0x{orig_5d5:02X}, ep+0x5D7=0x{orig_5d7:02X}")

    # Configure Mode Page 0x05: Test Write = 1 (bit4 of byte 2), Write Type = 0 (Packet) or 1 (TAO), Track Mode = 0 (Audio), Data Block Type = 0 (Raw Audio 2352)
    # Mode Select(10) header is 8 bytes (zeros), followed by Page 0x05 (52 bytes usually)
    hdr_len = 8
    page = bytearray(mp[hdr_len:])
    if len(page) >= 16:
        page[0] &= 0x3F  # clear PS bit
        # Byte 2: bit4=TestWrite(1), bits3..0=WriteType (0=Packet, 1=TAO)
        page[2] = (page[2] & 0xE0) | 0x10 | 0x00  # TestWrite=1, WriteType=0 (Packet/Variable - allows arbitrary LBA in FUN_000a0b00!)
        # Byte 3: Multi-session(bits7..6)=0, FP(bit5)=0 (Variable Packet!), Copy=0, TrackMode=0 (Audio)
        page[3] = 0x00
        # Byte 4: Data Block Type = 0 (Raw 2352-byte Audio, no scrambling!)
        page[4] = 0x00
        ms_data = bytes(8) + bytes(page)
        st2, sense2, _ = drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms_data)>>8)&0xFF, len(ms_data)&0xFF, 0], data_out=ms_data)
        print(f"MODE SELECT(10) Page 0x05 (TestWrite=1, Packet, Raw Audio 2352): st={st2}, sense={[hex(x) for x in sense2]}")

    # 3. Temporarily set ep+0x5D7 -> 0x92 (Incomplete) and test WRITE(10) at LBA 100000 (1 sector, TestWrite=1!)
    drv.write_sfr8(ep + 0x5D7, (orig_5d7 & ~0x06) | 0x02)
    sector = b"\x00" * 2352
    cdb_w10 = [
        0x2A, 0,
        (START_LBA >> 24) & 0xFF, (START_LBA >> 16) & 0xFF, (START_LBA >> 8) & 0xFF, START_LBA & 0xFF,
        0, 0, 1, 0
    ]
    stw, sensew, _ = drv.scsi(cdb_w10, data_out=sector, timeout=15)
    print(f"TEST WRITE(10) at LBA {START_LBA} (with ep+0x5D7=Incomplete): st={stw}, sense={[hex(x) for x in sensew]}")

    # Restore ep+0x5D7
    drv.write_sfr8(ep + 0x5D7, orig_5d7)
    print(f"Restored ep+0x5D7=0x{drv.read_sfr8(ep + 0x5D7):02X}")
