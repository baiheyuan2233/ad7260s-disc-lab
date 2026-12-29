"""
Experiment 1: Live With-Disc Laser Power / Servo Readout & NEC-VariRec Verification
"""
import time
from ad7260s_laser_lab import AD7260SLab


def dump_power(drv, tag):
    regs = [0x4E44, 0x4E45, 0x4E46, 0x4E47, 0x4E48, 0x4E9A]
    vals = {r: drv.read_sfr8(r) for r in regs}
    dsps = {r: drv.read_dsp16(r) for r in [0x0001, 0x0101, 0x0021, 0x0121]}
    ldd = drv.read_ldd_serial()
    print(f"[{tag}]")
    print("  DACs: " + " ".join(f"{r:04X}=0x{v:02X}" for r, v in vals.items()) + f" | LDD=0x{ldd:02X}")
    print("  DSP : " + " ".join(f"{r:04X}=0x{v:04X}" for r, v in dsps.items()))
    return vals, dsps


def main():
    with AD7260SLab("E") as drv:
        # 1. Check TEST UNIT READY
        st, sense, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
        print(f"TUR: st={st} sense={[hex(x) for x in sense]}")
        if st != 0:
            print("Drive not ready (no disc or tray open). Trying READ DISC INFO anyway...")
        st_di, sense_di, di = drv.scsi([0x51, 0, 0, 0, 0, 0, 0, 0, 32, 0], data_in_len=32)
        if st_di == 0 and len(di) >= 3:
            disc_status = di[2] & 3
            print(f"Disc Info: status={disc_status} (0=Empty,1=Incomplete,2=Complete), raw[:8]={list(di[:8])}")
        else:
            print(f"Disc Info failed: st={st_di} sense={[hex(x) for x in sense_di]}")

        # Read baseline (idle)
        dump_power(drv, "Baseline (before seek/read)")

        # Wake servo & laser with SEEK(10) LBA 0 and READ(10) 1 sector (if ready)
        if st == 0:
            st_sk, sense_sk, _ = drv.scsi([0x2B, 0, 0, 0, 0, 0, 0, 0, 0, 0])
            print(f"SEEK(10) LBA 0: st={st_sk} sense={[hex(x) for x in sense_sk]}")
            st_rd, sense_rd, _ = drv.scsi([0x28, 0, 0, 0, 0, 0, 0, 0, 1, 0], data_in_len=2048)
            print(f"READ(10) LBA 0: st={st_rd} sense={[hex(x) for x in sense_rd]}")
            dump_power(drv, "Active (immediately after READ LBA 0)")

        # Test NEC-VariRec (0xCF case 0, sub=0xEE)
        # Try param=5 (Write Power DAC), param=7 (Read/Erase DAC), param=0/2 (DSP)
        print("\n=== Testing NEC-VariRec (0xCF case 0, sub=0xEE, param=5 Write Power) ===")
        for off in [+8, -8, 0]:
            st_v, sense_v, _ = drv.set_varirec_offset(off, param=5, immediate=True)
            print(f"set_varirec(off={off:+d}, param=5, imm=True) -> st={st_v} sense={[hex(x) for x in sense_v]}")
            dump_power(drv, f"After param=5 off={off:+d}")

        print("\n=== Testing 0xCF sub=0xEE param=7 (Read/Erase Power DAC) ===")
        for off in [+4, -4, 0]:
            st_v, sense_v, _ = drv.set_varirec_offset(off, param=7, immediate=True)
            print(f"set_varirec(off={off:+d}, param=7, imm=True) -> st={st_v} sense={[hex(x) for x in sense_v]}")
            dump_power(drv, f"After param=7 off={off:+d}")


if __name__ == "__main__":
    main()
