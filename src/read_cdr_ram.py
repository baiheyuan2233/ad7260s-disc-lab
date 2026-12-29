import struct
from ad7260s_ctl import AD7260S
ep = 0x82A0
with AD7260S("E") as drv:
    v524 = struct.unpack("<i", drv.read_sfr_block(ep + 0x524, 4))[0]
    v5d4 = drv.read_sfr8(ep + 0x5D4)
    v5d5 = drv.read_sfr8(ep + 0x5D5)
    v5d7 = drv.read_sfr8(ep + 0x5D7)
    v645 = drv.read_sfr8(ep + 0x645)
    v64a = drv.read_sfr8(ep + 0x64A)
    v64f = drv.read_sfr8(ep + 0x64F)
    v686 = drv.read_sfr8(ep + 0x686)
    vba9 = drv.read_sfr8(ep + 0xBA9)
    print(f"ep+0x524 (CD Max LBA) = {v524} (0x{v524 & 0xFFFFFFFF:08X})")
    print(f"ep+0x5D4 (Disc Type)  = 0x{v5d4:02X}")
    print(f"ep+0x5D5 (Flags)      = 0x{v5d5:02X} (bit6 WP/Finalized={(v5d5>>6)&1}, bit3={(v5d5>>3)&1})")
    print(f"ep+0x5D7 (Disc Stat)  = 0x{v5d7:02X}")
    print(f"ep+0x645 (Last Trk)   = {v645}")
    print(f"ep+0x64A (Open Trk)   = {v64a}")
    print(f"ep+0x64F              = 0x{v64f:02X}")
    print(f"ep+0x686              = 0x{v686:02X}")
    print(f"ep+0xBA9 (Writing)    = 0x{vba9:02X}")
