"""
Burn a 1.5mm wide calibration cross ring on Sony AD-7260S (LBA 105,000 .. 120,000)
to verify EFM dye contrast and calibrate exact CD-R track pitch before burning the full map.
"""
import math
import struct
import time
import numpy as np
from ad7260s_ctl import AD7260S

EP = 0x82A0
START_LBA = 105000
END_LBA = 120000
CHUNK_SEC = 24  # 24 * 2352 = 56,448 bytes per WRITE(10)

# Nominal 80-min CD-R geometry (ATIP 79:59:71 = 359,846 sectors)
R0 = 25.0        # mm at LBA 0
R_MAX = 58.0     # mm at N_MAX
N_MAX = 359846.0
K_AREA = (R_MAX * R_MAX - R0 * R0) / N_MAX  # mm^2 / sector
V_LIN = 1200.0   # mm/s (1.20 m/s nominal 80-min CD-R CLV)
PITCH = (math.pi * K_AREA * 75.0) / V_LIN   # ~0.0014945 mm (1.4945 um)

# Pre-build byte patterns for bright/dark
PAT_BG = np.zeros(2352, dtype=np.uint8)
PAT_ALT = np.tile(np.array([0x55, 0xAA, 0x33, 0xCC], dtype=np.uint8), 2352 // 4)
rng = np.random.default_rng(42)
PAT_RND = rng.integers(0, 256, size=2352, dtype=np.uint8)

# Subdivide each sector into 16 angular segments (147 bytes each -> 16 * 147 = 2352)
SEGS = 16
SEG_BYTES = 2352 // SEGS  # 147


def build_chunk(lba_start, count):
    # Compute angle at each (sector, sub-segment)
    s_idx = np.arange(count, dtype=np.float64)[:, None] + lba_start
    f_idx = (np.arange(SEGS, dtype=np.float64)[None, :] + 0.5) / SEGS
    t = s_idx + f_idx  # shape (count, SEGS)
    r = np.sqrt(R0 * R0 + K_AREA * t)
    turns = (r - R0) / PITCH
    angle_deg = (turns % 1.0) * 360.0  # [0, 360)

    out = np.zeros((count, SEGS, SEG_BYTES), dtype=np.uint8)
    # Spokes at 0 deg and 180 deg -> PAT_ALT (20 deg wide: [-10..10], [170..190])
    m_alt = (angle_deg < 10.0) | (angle_deg >= 350.0) | ((angle_deg >= 170.0) & (angle_deg < 190.0))
    # Spokes at 90 deg and 270 deg -> PAT_RND (20 deg wide: [80..100], [260..280])
    m_rnd = ((angle_deg >= 80.0) & (angle_deg < 100.0)) | ((angle_deg >= 260.0) & (angle_deg < 280.0))

    # Fill
    out[m_alt] = PAT_ALT[:SEG_BYTES]
    out[m_rnd] = PAT_RND[:SEG_BYTES]
    return out.tobytes()


def main():
    print(f"Calibration ring: LBA {START_LBA} -> {END_LBA} ({END_LBA - START_LBA} sectors)")
    print(f"Geometry: R0={R0}mm, R_MAX={R_MAX}mm, PITCH={PITCH*1000:.4f} um")

    with AD7260S("E") as drv:
        # 1. Set CD write speed to 16x (16 * 176.4 = 2822 KB/s)
        spd = 2822
        st, sense, _ = drv.scsi([0xBB, 0, 0xFF, 0xFF, (spd >> 8) & 0xFF, spd & 0xFF, 0, 0, 0, 0, 0, 0])
        print(f"SET CD SPEED 16x: st={st}, sense={[hex(x) for x in sense]}")

        # 2. Mode Select(10) Page 0x05: BUFE=1, TestWrite=0 (REAL BURN!), WriteType=1 (TAO), Raw Audio 2352
        st, sense, mp = drv.scsi([0x5A, 0, 0x05, 0, 0, 0, 0, 0, 64, 0], data_in_len=64)
        page = bytearray(mp[8:])
        page[0] &= 0x3F
        page[2] = 0x40 | 0x01  # BUFE=1, TestWrite=0 (REAL LASER), WriteType=1 (TAO)
        page[3] = 0x00         # Audio
        page[4] = 0x00         # Raw 2352 unscrambled Audio
        page[8] = 0x00
        ms_data = bytes(8) + bytes(page)
        st2, sense2, _ = drv.scsi([0x55, 0x10, 0, 0, 0, 0, 0, (len(ms_data) >> 8) & 0xFF, len(ms_data) & 0xFF, 0], data_out=ms_data)
        print(f"MODE SELECT(10) REAL BURN (TAO Raw Audio): st={st2}, sense={[hex(x) for x in sense2]}")
        if st2 != 0:
            raise RuntimeError("MODE SELECT failed, aborting!")

        # 3. 1-byte RAM patch: ep+0x5D7 -> Empty (0x90)
        orig_5d7 = drv.read_sfr8(EP + 0x5D7)
        drv.write_sfr8(EP + 0x5D7, orig_5d7 & ~0x06)

        t0 = time.time()
        try:
            # First chunk at START_LBA (16 sectors)
            first_cnt = 16
            data0 = build_chunk(START_LBA, first_cnt)
            cdb0 = [0x2A, 0, (START_LBA >> 24) & 0xFF, (START_LBA >> 16) & 0xFF, (START_LBA >> 8) & 0xFF, START_LBA & 0xFF, 0, 0, first_cnt, 0]
            stw, sensew, _ = drv.scsi(cdb0, data_out=data0, timeout=30)
            print(f"First WRITE(10) LBA={START_LBA}: st={stw}, sense={[hex(x) for x in sensew]}")
            if stw != 0:
                raise RuntimeError(f"First write failed: {sensew}")

            # Read expected next LBA (START_LBA + 150 pregap + 16)
            cur_lba = struct.unpack("<i", drv.read_sfr_block(EP + 0x808, 4))[0]
            print(f"Continuous stream starting at LBA={cur_lba} ...")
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
                if written % 2400 < CHUNK_SEC:
                    print(f"  Progress: LBA {cur_lba}/{END_LBA} ({(cur_lba-START_LBA)*100/(END_LBA-START_LBA):.1f}%, {time.time()-t0:.1f}s)")

            print("Flushing cache (SYNCHRONIZE CACHE 0x35)...")
            sts, senses, _ = drv.scsi([0x35, 0, 0, 0, 0, 0, 0, 0, 0, 0], timeout=45)
            print(f"SYNC CACHE: st={sts}, sense={[hex(x) for x in senses]} (total {time.time()-t0:.1f}s)")

            for _ in range(20):
                stt, _, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
                if stt == 0:
                    break
                time.sleep(0.5)
        finally:
            drv.write_sfr8(EP + 0x5D7, orig_5d7)

        # Eject tray so user can inspect the calibration ring under light!
        ste, sensee, _ = drv.scsi([0x1B, 0, 0, 0, 0x02, 0])
        print(f"EJECT tray: st={ste}, sense={[hex(x) for x in sensee]}")


if __name__ == "__main__":
    main()
