"""
Burn EFM contrast reference bands (solid 0x00 vs solid 0x49) + 5-step 180-degree pitch sweep
on Sony AD-7260S (LBA 122,000 .. 141,000).
"""
import math
import struct
import time
import numpy as np
from ad7260s_ctl import AD7260S

EP = 0x82A0
START_LBA = 122000
END_LBA = 141000
CHUNK_SEC = 24

R0 = 25.0
R_MAX = 58.0
N_MAX = 359846.0
K_AREA = (R_MAX * R_MAX - R0 * R0) / N_MAX

SEGS = 16
SEG_BYTES = 2352 // SEGS  # 147

# Band definitions: (lba_start, lba_end, mode, pitch_mm)
BANDS = [
    (122000, 124000, "solid_00", 0.00150),
    (124000, 126000, "solid_49", 0.00150),
    (126000, 129000, "half",     0.00148),
    (129000, 132000, "half",     0.00150),
    (132000, 135000, "half",     0.00152),
    (135000, 138000, "half",     0.00154),
    (138000, 141000, "half",     0.00156),
]


def build_chunk(lba_start, count):
    out = np.zeros((count, SEGS, SEG_BYTES), dtype=np.uint8)
    s_vals = np.arange(count, dtype=np.float64) + lba_start
    f_idx = (np.arange(SEGS, dtype=np.float64)[None, :] + 0.5) / SEGS

    for b_start, b_end, mode, pitch in BANDS:
        sel = (s_vals >= b_start) & (s_vals < b_end)
        if not np.any(sel):
            continue
        if mode == "solid_00":
            out[sel] = 0x00
        elif mode == "solid_49":
            out[sel] = 0x49
        elif mode == "half":
            t = s_vals[sel, None] + f_idx
            r = np.sqrt(R0 * R0 + K_AREA * t)
            turns = (r - R0) / pitch
            dark = (turns % 1.0) < 0.5
            sub = out[sel]
            sub[dark] = 0x49
            out[sel] = sub
    return out.tobytes()


def main():
    with AD7260S("E") as drv:
        # Close tray if open & wait for disc ready
        drv.scsi([0x1B, 0, 0, 0, 0x03, 0], timeout=20)
        print("Waiting for disc ready...")
        for _ in range(30):
            st, sense, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
            if st == 0:
                break
            time.sleep(0.5)
        print(f"TUR: st={st}, sense={[hex(x) for x in sense]}")
        if st != 0:
            raise RuntimeError("Disc not ready! Please close tray and retry.")

        # Set 16x write speed
        spd = 2822
        drv.scsi([0xBB, 0, 0xFF, 0xFF, (spd >> 8) & 0xFF, spd & 0xFF, 0, 0, 0, 0, 0, 0])

        # Mode Select(10): REAL BURN (TestWrite=0), TAO, Raw Audio 2352
        st, sense, mp = drv.scsi([0x5A, 0, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
        page = bytearray(mp[8:])
        page[0] &= 0x3F
        page[2] = 0x40 | 0x01
        page[3] = 0x00
        page[4] = 0x00
        page[8] = 0x00
        ms_data = bytes(8) + bytes(page)
        st2, sense2, _ = drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms_data) >> 8) & 0xFF, len(ms_data) & 0xFF, 0], data_out=ms_data)
        print(f"MODE SELECT(10): st={st2}, sense={[hex(x) for x in sense2]}")
        if st2 != 0:
            raise RuntimeError(f"MODE SELECT failed: {sense2}")

        orig_5d7 = drv.read_sfr8(EP + 0x5D7)
        drv.write_sfr8(EP + 0x5D7, orig_5d7 & ~0x06)

        t0 = time.time()
        try:
            first_cnt = 16
            data0 = build_chunk(START_LBA, first_cnt)
            cdb0 = [0x2A, 0, (START_LBA >> 24) & 0xFF, (START_LBA >> 16) & 0xFF, (START_LBA >> 8) & 0xFF, START_LBA & 0xFF, 0, 0, first_cnt, 0]
            stw, sensew, _ = drv.scsi(cdb0, data_out=data0, timeout=30)
            print(f"First WRITE(10) LBA={START_LBA}: st={stw}, sense={[hex(x) for x in sensew]}")
            if stw != 0:
                raise RuntimeError(f"First write failed: {sensew}")

            cur_lba = struct.unpack("<i", drv.read_sfr_block(EP + 0x808, 4))[0]
            print(f"Streaming from LBA={cur_lba} to {END_LBA}...")
            written = first_cnt

            while cur_lba < END_LBA:
                cnt = min(CHUNK_SEC, END_LBA - cur_lba)
                buf = build_chunk(cur_lba, cnt)
                cdb = [0x2A, 0, (cur_lba >> 24) & 0xFF, (cur_lba >> 16) & 0xFF, (cur_lba >> 8) & 0xFF, cur_lba & 0xFF, 0, 0, cnt, 0]
                stw, sensew, _ = drv.scsi(cdb, data_out=buf, timeout=30)
                if stw != 0:
                    print(f"ERROR at LBA={cur_lba}: st={stw}, sense={[hex(x) for x in sensew]}")
                    break
                cur_lba += cnt
                written += cnt
                if written % 3000 < CHUNK_SEC:
                    print(f"  Progress: LBA {cur_lba}/{END_LBA} ({(cur_lba-START_LBA)*100/(END_LBA-START_LBA):.1f}%, {time.time()-t0:.1f}s)")

            sts, senses, _ = drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0], timeout=45)
            print(f"SYNC CACHE: st={sts}, sense={[hex(x) for x in senses]} (total {time.time()-t0:.1f}s)")
            for _ in range(20):
                stt, _, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
                if stt == 0:
                    break
                time.sleep(0.5)
        finally:
            drv.write_sfr8(EP + 0x5D7, orig_5d7)

        ste, _, _ = drv.scsi([0x1B, 0, 0, 0, 0x02, 0])
        print(f"EJECT: st={ste}")


if __name__ == "__main__":
    main()
