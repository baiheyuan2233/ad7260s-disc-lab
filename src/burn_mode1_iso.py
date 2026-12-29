"""
Burn pre-calibrated Mode1/2048 map ISO (map-data-101584.iso) onto the blank outer ring
of an already-finalized CD-R on Sony AD-7260S using 1-byte V850ES RAM bypass.
"""
import argparse
import os
import struct
import time
from ad7260s_ctl import AD7260S

EP = 0x82A0
ISO_PATH = r"D:\AI_Workspace\Codex\2026-11-17\https-github-com-jiafeimiao-k-cat\outputs\Batch-5CD-20261126\Corrected-Candidate\map-data-101584.iso"
TARGET_START_LBA = 101584
CHUNK_SEC = 28  # 28 * 2048 = 57,344 bytes (< 64KB safe USB-SATA transfer)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iso", default=ISO_PATH)
    ap.add_argument("--drive", default="E")
    ap.add_argument("--speed", type=int, default=16)
    ap.add_argument("--test", action="store_true", help="Simulation only (64 sectors, TestWrite=1)")
    args = ap.parse_args()

    fsize = os.path.getsize(args.iso)
    total_sec = fsize // 2048
    print(f"ISO: {args.iso} ({total_sec} Mode1/2048 sectors, {fsize/1048576:.1f} MB)")

    with AD7260S(args.drive) as drv:
        # Ensure ready
        for _ in range(20):
            st, sense, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
            if st == 0:
                break
            time.sleep(0.5)
        if st != 0:
            raise RuntimeError(f"Drive not ready: st={st} sense={sense}")

        # Set CD write speed (16x = 2822 KB/s)
        spd_kbs = int(args.speed * 176.4)
        drv.scsi([0xBB, 0, 0xFF, 0xFF, (spd_kbs >> 8) & 0xFF, spd_kbs & 0xFF, 0, 0, 0, 0, 0, 0])

        # Mode Select(10) Page 0x05: BUFE=1, TestWrite, WriteType=1 (TAO), TrackMode=4 (Data), DataBlockType=8 (Mode1/2048)
        st, sense, mp = drv.scsi([0x5A, 0, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
        page = bytearray(mp[8:])
        page[0] &= 0x3F
        page[2] = 0x40 | (0x10 if args.test else 0x00) | 0x01
        page[3] = 0x04  # TrackMode = 4 (Data, uninterrupted)
        page[4] = 0x08  # DataBlockType = 8 (Mode 1, 2048 bytes/sector)
        page[8] = 0x00  # SessionFormat = 0 (CD-ROM)
        ms_data = bytes(8) + bytes(page)
        st2, sense2, _ = drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms_data) >> 8) & 0xFF, len(ms_data) & 0xFF, 0], data_out=ms_data)
        print(f"MODE SELECT(10) TAO Mode1/2048 ({'SIM' if args.test else 'REAL'}): st={st2}, sense={[hex(x) for x in sense2]}")
        if st2 != 0:
            raise RuntimeError(f"MODE SELECT failed: {sense2}")

        # 1-byte RAM Empty bypass
        orig_5d7 = drv.read_sfr8(EP + 0x5D7)
        drv.write_sfr8(EP + 0x5D7, orig_5d7 & ~0x06)

        t0 = time.time()
        try:
            # Start 150 sectors BEFORE TARGET_START_LBA so that after the 150-sector TAO pregap,
            # sector 0 of map-data-101584.iso lands at EXACTLY TARGET_START_LBA (101584)!
            cmd_start = TARGET_START_LBA - 150
            with open(args.iso, "rb") as f:
                first_cnt = 16
                buf0 = f.read(first_cnt * 2048)
                cdb0 = [0x2A, 0, (cmd_start >> 24) & 0xFF, (cmd_start >> 16) & 0xFF,
                        (cmd_start >> 8) & 0xFF, cmd_start & 0xFF, 0, 0, first_cnt, 0]
                stw, sensew, _ = drv.scsi(cdb0, data_out=buf0, timeout=30)
                cur_lba = struct.unpack("<i", drv.read_sfr_block(EP + 0x808, 4))[0]
                print(f"First WRITE(10) cmd_lba={cmd_start} (16 sec): st={stw}, sense={[hex(x) for x in sensew]}, next ep+0x808={cur_lba} (expected {TARGET_START_LBA + first_cnt})")
                if stw != 0:
                    raise RuntimeError(f"First write failed: {sensew}")

                max_to_write = 64 if args.test else total_sec
                written = first_cnt
                last_pct = -1

                while written < max_to_write:
                    cnt = min(CHUNK_SEC, max_to_write - written)
                    buf = f.read(cnt * 2048)
                    if len(buf) < cnt * 2048:
                        break
                    cdb = [0x2A, 0, (cur_lba >> 24) & 0xFF, (cur_lba >> 16) & 0xFF,
                           (cur_lba >> 8) & 0xFF, cur_lba & 0xFF, 0, 0, cnt, 0]
                    stw, sensew, _ = drv.scsi(cdb, data_out=buf, timeout=30)
                    if stw != 0:
                        print(f"ERROR at LBA={cur_lba}: st={stw}, sense={[hex(x) for x in sensew]}")
                        break
                    cur_lba += cnt
                    written += cnt
                    pct = int(written * 100 / max_to_write)
                    if pct >= last_pct + 10:
                        last_pct = pct
                        print(f"  Progress: {pct:3d}% | LBA {cur_lba} | {time.time()-t0:.1f}s")

            print("Flushing cache (SYNCHRONIZE CACHE 0x35)...")
            sts, senses, _ = drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0], timeout=60)
            print(f"SYNC CACHE: st={sts}, sense={[hex(x) for x in senses]} (total {time.time()-t0:.1f}s)")
            for _ in range(30):
                stt, _, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
                if stt == 0:
                    break
                time.sleep(0.5)
        finally:
            drv.write_sfr8(EP + 0x5D7, orig_5d7)

        if not args.test:
            ste, _, _ = drv.scsi([0x1B, 0, 0, 0, 0x02, 0])
            print(f"EJECT: st={ste}")


if __name__ == "__main__":
    main()
