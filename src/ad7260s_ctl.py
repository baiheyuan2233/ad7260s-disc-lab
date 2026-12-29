"""
Sony Optiarc AD-7260S (Firmware 1.61 / NEC MC-10045 V850ES) Live SCSI Control & Inspection Tool
Uses native Windows IOCTL_SCSI_PASS_THROUGH_DIRECT (zero external dependencies).
"""
import ctypes
from ctypes import wintypes
import struct
import sys
import argparse

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

IOCTL_SCSI_PASS_THROUGH_DIRECT = 0x4D014
SCSI_IOCTL_DATA_OUT = 0
SCSI_IOCTL_DATA_IN = 1
SCSI_IOCTL_DATA_UNSPECIFIED = 2


class SCSI_PASS_THROUGH_DIRECT(ctypes.Structure):
    _fields_ = [
        ("Length", ctypes.c_ushort),
        ("ScsiStatus", ctypes.c_ubyte),
        ("PathId", ctypes.c_ubyte),
        ("TargetId", ctypes.c_ubyte),
        ("Lun", ctypes.c_ubyte),
        ("CdbLength", ctypes.c_ubyte),
        ("SenseInfoLength", ctypes.c_ubyte),
        ("DataIn", ctypes.c_ubyte),
        ("DataTransferLength", ctypes.c_uint32),
        ("TimeOutValue", ctypes.c_uint32),
        ("DataBuffer", ctypes.c_void_p),
        ("SenseInfoOffset", ctypes.c_uint32),
        ("Cdb", ctypes.c_ubyte * 16),
    ]


class SPTD_WITH_SENSE(ctypes.Structure):
    _fields_ = [
        ("sptd", SCSI_PASS_THROUGH_DIRECT),
        ("Filler", ctypes.c_uint32),
        ("SenseBuf", ctypes.c_ubyte * 32),
    ]


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
    ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE
]
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.DeviceIoControl.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
    ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p
]
kernel32.DeviceIoControl.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class AD7260S:
    def __init__(self, drive_letter="E"):
        path = f"\\\\.\\{drive_letter.rstrip(':')}:"
        self.handle = kernel32.CreateFileW(
            path, GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
        )
        if self.handle == INVALID_HANDLE_VALUE:
            err = ctypes.get_last_error()
            raise OSError(f"Failed to open {path} (WinError {err}). Try running as Administrator if error 5.")

    def close(self):
        if self.handle and self.handle != INVALID_HANDLE_VALUE:
            kernel32.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def scsi(self, cdb, data_in_len=0, data_out=None, timeout=10):
        s = SPTD_WITH_SENSE()
        s.sptd.Length = ctypes.sizeof(SCSI_PASS_THROUGH_DIRECT)
        s.sptd.CdbLength = len(cdb)
        s.sptd.SenseInfoLength = 32
        s.sptd.SenseInfoOffset = SPTD_WITH_SENSE.SenseBuf.offset
        s.sptd.TimeOutValue = timeout
        for i, b in enumerate(cdb):
            s.sptd.Cdb[i] = b

        if data_out is not None:
            buf = (ctypes.c_ubyte * len(data_out))(*data_out)
            s.sptd.DataIn = SCSI_IOCTL_DATA_OUT
            s.sptd.DataTransferLength = len(data_out)
            s.sptd.DataBuffer = ctypes.addressof(buf)
        elif data_in_len > 0:
            buf = (ctypes.c_ubyte * data_in_len)()
            s.sptd.DataIn = SCSI_IOCTL_DATA_IN
            s.sptd.DataTransferLength = data_in_len
            s.sptd.DataBuffer = ctypes.addressof(buf)
        else:
            buf = None
            s.sptd.DataIn = SCSI_IOCTL_DATA_UNSPECIFIED
            s.sptd.DataTransferLength = 0
            s.sptd.DataBuffer = 0

        ret_bytes = wintypes.DWORD(0)
        ok = kernel32.DeviceIoControl(
            self.handle, IOCTL_SCSI_PASS_THROUGH_DIRECT,
            ctypes.byref(s), ctypes.sizeof(s),
            ctypes.byref(s), ctypes.sizeof(s),
            ctypes.byref(ret_bytes), None
        )
        if not ok:
            err = ctypes.get_last_error()
            raise OSError(f"DeviceIoControl failed (WinError {err})")

        sense = bytes(s.SenseBuf[:18])
        sk = sense[2] & 0x0F if len(sense) > 13 else 0
        asc = sense[12] if len(sense) > 13 else 0
        ascq = sense[13] if len(sense) > 13 else 0
        data = bytes(buf[:s.sptd.DataTransferLength]) if (buf is not None and data_in_len > 0) else b""
        return s.sptd.ScsiStatus, (sk, asc, ascq), data

    def inquiry(self):
        st, sense, data = self.scsi([0x12, 0, 0, 0, 36, 0], data_in_len=36)
        return st, sense, data

    def get_build_id(self):
        """NEC 0xEE vendor command -> 10-byte internal build identifier"""
        return self.scsi([0xEE, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], data_in_len=10)

    def read_sfr8(self, offset16):
        """NEC 0xCE sub=5 (read): reads 1 byte at 0x03FF0000 + offset16"""
        hi = (offset16 >> 8) & 0xFF
        lo = offset16 & 0xFF
        st, sense, data = self.scsi([0xCE, 0, 0x15, hi, lo, 0, 0, 0, 0, 0, 0, 0], data_in_len=2)
        if st != 0:
            raise RuntimeError(f"0xCE read_sfr8(0x{offset16:04X}) failed: status={st} sense={sense}")
        return data[0]

    def write_sfr8(self, offset16, val8):
        """NEC 0xCE sub=5 (write): writes 1 byte to 0x03FF0000 + offset16"""
        hi = (offset16 >> 8) & 0xFF
        lo = offset16 & 0xFF
        st, sense, _ = self.scsi([0xCE, 0, 0x05, hi, lo, 0, val8 & 0xFF, 0, 0, 0, 0, 0])
        if st != 0:
            raise RuntimeError(f"0xCE write_sfr8(0x{offset16:04X}) failed: status={st} sense={sense}")

    def read_sfr_block(self, start_off16, length):
        return bytes(self.read_sfr8(start_off16 + i) for i in range(length))

    def read_hwreg_bulk(self, offset12, length):
        """NEC 0xCE sub=0x90 (bit7=1, bit4=1): bulk reads up to 4096 bytes of optical/servo hwregs"""
        st, sense, data = self.scsi([
            0xCE, 0, 0x90, (offset12 >> 8) & 0xFF, offset12 & 0xFF,
            0, 0, (length >> 8) & 0xFF, length & 0xFF, 0, 0, 0
        ], data_in_len=length)
        return st, sense, data

    def cf_read_ws_tables(self):
        """NEC 0xCF case 3: reads 10 write strategy version headers (80 bytes)"""
        return self.scsi([0xCF, 0x03, 0, 0, 0, 0, 0, 0, 0, 0x00, 0, 0], data_in_len=0x50)

    def find_ep_offset16(self):
        """
        Self-discover exact V850ES 'ep' offset in 0x03FF0000..0x03FFB000!
        When 0xCE sub=5 executes, *(ep + 0) == 0xCE, *(ep + 2) == 0x15, *(ep + 3) == hi, *(ep + 4) == lo!
        """
        for off in range(0x8000, 0xB000, 4):
            b0 = self.read_sfr8(off)
            if b0 == 0xCE:
                # Verify ep+2 == 0x15 and ep+3 == hi(off+3)
                b2 = self.read_sfr8(off + 2)
                if b2 == 0x15:
                    return off
        return None


def main():
    ap = argparse.ArgumentParser(description="Sony AD-7260S Live SCSI Control & State Inspector")
    ap.add_argument("--drive", default="E", help="Drive letter (default: E)")
    ap.add_argument("--probe", action="store_true", help="Run read-only live probe")
    ap.add_argument("--ep", type=lambda x: int(x, 0), default=None, help="Override ep 16-bit offset in 0x03FFxxxx")
    ap.add_argument("--set-complete-bypass", action="store_true", help="[WRITE RAM] Clear complete/write-protect bits in live RAM")
    args = ap.parse_args()

    with AD7260S(args.drive) as drv:
        st, sense, inq = drv.inquiry()
        print(f"INQUIRY (st={st}): {inq[8:36].decode('ascii', 'replace').strip()}")

        st, sense, bld = drv.get_build_id()
        print(f"0xEE Build ID (st={st}, sense={[hex(x) for x in sense]}): {bld!r}")

        st, sense, ws = drv.cf_read_ws_tables()
        print(f"0xCF case3 Write Strategy Versions (st={st}):")
        if st == 0:
            for i in range(0, len(ws), 8):
                print(f"  WS[{i//8:2d}]: {ws[i:i+8].decode('ascii', 'replace')}")

        ep = args.ep
        if ep is None:
            print("Scanning 0x03FF8000..0x03FFB000 via 0xCE sub=5 to auto-locate runtime 'ep'...")
            ep = drv.find_ep_offset16()
        if ep is None:
            print("Could not auto-locate ep in 0x8000..0xB000.")
            return
        print(f"==> FOUND runtime ep = 0x03FF{ep:04X}!")

        max_lba = struct.unpack("<I", drv.read_sfr_block(ep + 0x544, 4))[0]
        disc_type = drv.read_sfr8(ep + 0x5D4)
        disc_stat = drv.read_sfr8(ep + 0x5D7)
        dvd_plus_stat = drv.read_sfr8(ep + 0xC50)
        wp_flags = drv.read_sfr8(ep + 0xC54)
        track_max_lba = struct.unpack("<I", drv.read_sfr_block(ep + 0x88C, 4))[0]

        stat_names = {0: "Empty", 1: "Incomplete/Appendable", 2: "COMPLETE (Finalized)", 3: "Other/3"}
        print("\n=== LIVE DISC & WRITE-GATE STATE (READ FROM V850ES RAM) ===")
        print(f"  ep + 0x5D4 (Disc Type)        : 0x{disc_type:02X} ({chr(disc_type) if 32<=disc_type<127 else '?'})")
        print(f"  ep + 0x5D7 (Disc Status)      : 0x{disc_stat:02X} -> status={(disc_stat & 7)>>1} ({stat_names.get((disc_stat & 7)>>1)})")
        print(f"  ep + 0xC50 (DVD+R Status)     : 0x{dvd_plus_stat:02X} -> status={(dvd_plus_stat & 7)>>1} ({stat_names.get((dvd_plus_stat & 7)>>1)})")
        print(f"  ep + 0xC54 (WP/RO Flags)      : 0x{wp_flags:02X}")
        print(f"  ep + 0x544 (Global Max LBA)   : 0x{max_lba:08X} ({max_lba} sectors)")
        print(f"  ep + 0x88C (Track Max LBA)    : 0x{track_max_lba:08X} ({track_max_lba} sectors)")

        if args.set_complete_bypass:
            print("\n[LIVE RAM PATCH] Clearing complete/WP status bits in V850ES RAM...")
            new_5d7 = (disc_stat & ~0x06) | 0x02   # Force Incomplete (1)
            new_c50 = (dvd_plus_stat & ~0x06) | 0x02
            new_c54 = wp_flags & ~0xF1             # Clear RO/WP bits
            drv.write_sfr8(ep + 0x5D7, new_5d7)
            drv.write_sfr8(ep + 0xC50, new_c50)
            drv.write_sfr8(ep + 0xC54, new_c54)
            print(f"  Updated: 0x5D7 -> 0x{drv.read_sfr8(ep+0x5D7):02X}, 0xC50 -> 0x{drv.read_sfr8(ep+0xC50):02X}, 0xC54 -> 0x{drv.read_sfr8(ep+0xC54):02X}")


if __name__ == "__main__":
    main()
