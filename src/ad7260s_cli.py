"""
AD-7260S Standalone CLI for AI Agents & Automation
Supports:
  - probe  : Read-only JSON inspection (drive model, TOC Lead-out, ATIP max LBA, V850ES RAM disc status)
  - burn   : Burn Mode1/2048 (.iso) or Raw Audio/2352 (.wav/.bin) onto finalized CD-R outer blank ring
             using 1-byte V850ES RAM bypass (no firmware flashing). Supports --test (Simulation mode).
  - tray   : Open or close drive tray.
"""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
import struct
import sys
import time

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

EP = 0x82A0  # Verified runtime V850ES ep offset in 0x03FF0000..0x03FFFFFF for AD-7260S 1.61


class SCSI_PASS_THROUGH_DIRECT(ctypes.Structure):
    _fields_ = [
        ("Length", ctypes.c_ushort), ("ScsiStatus", ctypes.c_ubyte),
        ("PathId", ctypes.c_ubyte), ("TargetId", ctypes.c_ubyte),
        ("Lun", ctypes.c_ubyte), ("CdbLength", ctypes.c_ubyte),
        ("SenseInfoLength", ctypes.c_ubyte), ("DataIn", ctypes.c_ubyte),
        ("DataTransferLength", ctypes.c_uint32), ("TimeOutValue", ctypes.c_uint32),
        ("DataBuffer", ctypes.c_void_p), ("SenseInfoOffset", ctypes.c_uint32),
        ("Cdb", ctypes.c_ubyte * 16),
    ]


class SPTD_WITH_SENSE(ctypes.Structure):
    _fields_ = [
        ("sptd", SCSI_PASS_THROUGH_DIRECT),
        ("Filler", ctypes.c_uint32),
        ("SenseBuf", ctypes.c_ubyte * 32),
    ]


k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
k32.CreateFileW.restype = wintypes.HANDLE
k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
k32.DeviceIoControl.restype = wintypes.BOOL
k32.CloseHandle.argtypes = [wintypes.HANDLE]


class AD7260S:
    def __init__(self, drive="E"):
        path = f"\\\\.\\{drive.rstrip(':')}:"
        self.handle = k32.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None)
        if self.handle == INVALID_HANDLE_VALUE:
            raise OSError(f"Cannot open {path} (WinError {ctypes.get_last_error()})")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        if self.handle and self.handle != INVALID_HANDLE_VALUE:
            k32.CloseHandle(self.handle)
            self.handle = None

    def scsi(self, cdb, data_in_len=0, data_out=None, timeout=15):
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
        ret = wintypes.DWORD(0)
        if not k32.DeviceIoControl(self.handle, IOCTL_SCSI_PASS_THROUGH_DIRECT, ctypes.byref(s), ctypes.sizeof(s), ctypes.byref(s), ctypes.sizeof(s), ctypes.byref(ret), None):
            raise OSError(f"DeviceIoControl failed (WinError {ctypes.get_last_error()})")
        sense = bytes(s.SenseBuf[:18])
        sk, asc, ascq = sense[2] & 0x0F, sense[12], sense[13]
        data = bytes(buf[:s.sptd.DataTransferLength]) if (buf is not None and data_in_len > 0) else b""
        return s.sptd.ScsiStatus, (sk, asc, ascq), data

    def read_sfr8(self, off16):
        st, sense, d = self.scsi([0xCE, 0, 0x15, (off16 >> 8) & 0xFF, off16 & 0xFF, 0, 0, 0, 0, 0, 0, 0], data_in_len=2)
        if st != 0:
            raise RuntimeError(f"0xCE read_sfr8(0x{off16:04X}) failed: st={st} sense={sense}")
        return d[0]

    def write_sfr8(self, off16, val8):
        st, sense, _ = self.scsi([0xCE, 0, 0x05, (off16 >> 8) & 0xFF, off16 & 0xFF, 0, val8 & 0xFF, 0, 0, 0, 0, 0])
        if st != 0:
            raise RuntimeError(f"0xCE write_sfr8(0x{off16:04X}) failed: st={st} sense={sense}")

    def read_sfr_block(self, off16, n):
        return bytes(self.read_sfr8(off16 + i) for i in range(n))


def find_wav_data(path):
    fsize = os.path.getsize(path)
    with open(path, "rb") as f:
        hdr = f.read(12)
        if len(hdr) == 12 and hdr[:4] == b"RIFF" and hdr[8:12] == b"WAVE":
            while True:
                ch = f.read(8)
                if len(ch) < 8:
                    raise ValueError("Invalid WAV: missing data chunk")
                cid, csz = ch[:4], struct.unpack("<I", ch[4:8])[0]
                if cid == b"data":
                    return f.tell(), min(csz, fsize - f.tell())
                f.seek(csz + (csz & 1), os.SEEK_CUR)
    return 0, fsize


def cmd_probe(args):
    with AD7260S(args.drive) as drv:
        st, _, inq = drv.scsi([0x12, 0, 0, 0, 36, 0], data_in_len=36)
        model = inq[8:36].decode("ascii", "replace").strip() if st == 0 else ""
        tur_st, tur_sense, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
        info = {
            "drive": args.drive.rstrip(":") + ":",
            "model": model,
            "is_ad7260s": "AD-7260S" in model,
            "ready": tur_st == 0,
            "tur_sense": [hex(x) for x in tur_sense],
        }
        if tur_st == 0:
            tracks = []
            leadout = None
            st_toc, _, toc = drv.scsi([0x43, 0, 0, 0, 0, 0, 0, 0x01, 0x00, 0], data_in_len=256)
            if st_toc == 0:
                tlen = struct.unpack(">H", toc[:2])[0] + 2
                for off in range(4, min(tlen, len(toc)) - 7, 8):
                    trk = toc[off + 2]
                    lba = struct.unpack(">I", toc[off + 4:off + 8])[0]
                    if trk == 0xAA:
                        leadout = lba
                    else:
                        tracks.append({"track": trk, "start_lba": lba, "ctrl": hex(toc[off + 1])})

            atip_leadin = None
            atip_max_lba = None
            st_a, _, atip = drv.scsi([0x43, 0, 4, 0, 0, 0, 0, 0x00, 0x20, 0], data_in_len=32)
            if st_a == 0 and len(atip) >= 16:
                atip_leadin = f"{atip[8]:02d}:{atip[9]:02d}:{atip[10]:02d}"
                atip_max_lba = (atip[12] * 60 + atip[13]) * 75 + atip[14] - 150

            d5d4 = drv.read_sfr8(EP + 0x5D4)
            d5d7 = drv.read_sfr8(EP + 0x5D7)
            max_lba_ram = struct.unpack("<i", drv.read_sfr_block(EP + 0x524, 4))[0]
            stat_code = (d5d7 & 7) >> 1
            safe_start = (leadout + 9000) if leadout is not None else 0

            info.update({
                "disc_type_hex": hex(d5d4),
                "disc_status_code": stat_code,
                "disc_status": {0: "empty", 1: "incomplete", 2: "complete"}.get(stat_code, "other"),
                "ep_5d7_hex": hex(d5d7),
                "tracks": tracks,
                "leadout_lba": leadout,
                "atip_leadin_msf": atip_leadin,
                "atip_max_lba": atip_max_lba,
                "ram_max_lba": max_lba_ram,
                "recommended_outer_start_lba": safe_start,
                "recommended_outer_end_lba": (atip_max_lba - 4000) if atip_max_lba else None,
            })
        print(json.dumps(info, ensure_ascii=False, indent=2))


def cmd_burn(args):
    sec_sz = 2048 if args.mode == "mode1" else 2352
    chunk_sec = 28 if args.mode == "mode1" else 26
    data_off, data_sz = (0, os.path.getsize(args.input)) if args.mode == "mode1" else find_wav_data(args.input)
    total_sec = data_sz // sec_sz
    max_sec = args.limit_sectors if args.limit_sectors else (64 if args.test else total_sec)

    with AD7260S(args.drive) as drv:
        drv.scsi([0x1B, 0, 0, 0, 0x03, 0], timeout=20)
        for _ in range(30):
            st, sense, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
            if st == 0:
                break
            time.sleep(0.5)
        if st != 0:
            raise RuntimeError(f"Drive not ready: st={st} sense={sense}")

        _, _, inq = drv.scsi([0x12, 0, 0, 0, 36, 0], data_in_len=36)
        model = inq[8:36].decode("ascii", "replace").strip()
        if "AD-7260S" not in model:
            raise RuntimeError(f"Safety abort: drive is '{model}', expected AD-7260S!")

        spd_kbs = int(args.speed * 176.4)
        drv.scsi([0xBB, 0, 0xFF, 0xFF, (spd_kbs >> 8) & 0xFF, spd_kbs & 0xFF, 0, 0, 0, 0, 0, 0])

        st, sense, mp = drv.scsi([0x5A, 0, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
        page = bytearray(mp[8:])
        page[0] &= 0x3F
        page[2] = 0x40 | (0x10 if args.test else 0x00) | 0x01
        page[3] = 0x04 if args.mode == "mode1" else 0x00
        page[4] = 0x08 if args.mode == "mode1" else 0x00
        page[8] = 0x00
        ms = bytes(8) + bytes(page)
        st2, sense2, _ = drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms) >> 8) & 0xFF, len(ms) & 0xFF, 0], data_out=ms)
        if st2 != 0:
            raise RuntimeError(f"MODE SELECT failed: st={st2} sense={sense2}")

        orig_5d7 = drv.read_sfr8(EP + 0x5D7)
        drv.write_sfr8(EP + 0x5D7, orig_5d7 & ~0x06)
        t0 = time.time()
        try:
            cmd_start = args.start_lba - 150
            with open(args.input, "rb") as f:
                f.seek(data_off + args.file_skip_sectors * sec_sz)
                first_cnt = 16
                buf0 = f.read(first_cnt * sec_sz)
                cdb0 = [0x2A, 0, (cmd_start >> 24) & 0xFF, (cmd_start >> 16) & 0xFF, (cmd_start >> 8) & 0xFF, cmd_start & 0xFF, 0, 0, first_cnt, 0]
                stw, sensew, _ = drv.scsi(cdb0, data_out=buf0, timeout=30)
                cur_lba = struct.unpack("<i", drv.read_sfr_block(EP + 0x808, 4))[0]
                print(f"First WRITE(10): cmd_lba={cmd_start}, st={stw}, sense={[hex(x) for x in sensew]}, next_lba={cur_lba} (expected {args.start_lba + first_cnt})")
                if stw != 0:
                    raise RuntimeError(f"First WRITE failed: {sensew}")
                if cur_lba != args.start_lba + first_cnt:
                    raise RuntimeError(f"Alignment mismatch! Got {cur_lba}, expected {args.start_lba + first_cnt}")

                written = first_cnt
                last_pct = -1
                while written < max_sec:
                    cnt = min(chunk_sec, max_sec - written)
                    buf = f.read(cnt * sec_sz)
                    if len(buf) < cnt * sec_sz:
                        break
                    cdb = [0x2A, 0, (cur_lba >> 24) & 0xFF, (cur_lba >> 16) & 0xFF, (cur_lba >> 8) & 0xFF, cur_lba & 0xFF, 0, 0, cnt, 0]
                    stw, sensew, _ = drv.scsi(cdb, data_out=buf, timeout=30)
                    if stw != 0:
                        raise RuntimeError(f"WRITE error @ LBA {cur_lba}: st={stw} sense={sensew}")
                    cur_lba += cnt
                    written += cnt
                    pct = int(written * 100 / max_sec)
                    if pct >= last_pct + 10:
                        last_pct = pct
                        print(f"Progress: {pct:3d}% | LBA {cur_lba} | {time.time()-t0:.1f}s", flush=True)

            sts, senses, _ = drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0], timeout=60)
            print(f"SYNC CACHE: st={sts}, sense={[hex(x) for x in senses]}, elapsed={time.time()-t0:.1f}s")
            for _ in range(30):
                if drv.scsi([0x00, 0, 0, 0, 0, 0])[0] == 0:
                    break
                time.sleep(0.5)
        finally:
            drv.write_sfr8(EP + 0x5D7, orig_5d7)

        if not args.test and not args.no_eject:
            drv.scsi([0x1B, 0, 0, 0, 0x02, 0])
            print("Tray ejected.")


def cmd_tray(args):
    with AD7260S(args.drive) as drv:
        drv.scsi([0x1B, 0, 0, 0, 0x02 if args.action == "eject" else 0x03, 0], timeout=20)
        print(f"Tray {args.action} OK.")


def main():
    ap = argparse.ArgumentParser(description="AD-7260S Sealed CD-R Outer-Ring Art CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("probe", help="Inspect drive & disc status as JSON")
    p1.add_argument("--drive", default="E")
    p1.set_defaults(func=cmd_probe)

    p2 = sub.add_parser("burn", help="Burn Mode1 ISO or Raw Audio onto finalized CD-R outer ring")
    p2.add_argument("--input", required=True, help="Path to Mode1 .iso or Raw Audio .wav/.bin")
    p2.add_argument("--drive", default="E")
    p2.add_argument("--mode", choices=["mode1", "audio2352"], default="mode1")
    p2.add_argument("--start-lba", type=int, required=True, help="Exact physical start LBA of image byte 0 (e.g. 101584)")
    p2.add_argument("--file-skip-sectors", type=int, default=0, help="Sectors to skip from start of input file (use 0 for pre-sliced ISO)")
    p2.add_argument("--limit-sectors", type=int, default=0, help="Optional sector cap")
    p2.add_argument("--speed", type=int, default=16)
    p2.add_argument("--test", action="store_true", help="Simulation only (TestWrite=1)")
    p2.add_argument("--no-eject", action="store_true")
    p2.set_defaults(func=cmd_burn)

    p3 = sub.add_parser("tray", help="Eject or close drive tray")
    p3.add_argument("action", choices=["eject", "close"])
    p3.add_argument("--drive", default="E")
    p3.set_defaults(func=cmd_tray)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
