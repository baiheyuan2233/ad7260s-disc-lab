"""
Experiment 4: Live-verify NEC 0xCF case 0 Factory Telemetry & Diagnostics (Read-Only)
  - sub=0x04 (10B): Live optical/servo sensor readout
  - sub=0x07 (70B): Layer 0/1 servo calibration table
  - sub=0x02 (369B): Full APC/OPC/DSP servo telemetry dump
  - sub=0xF0 (0B): Factory servo mailbox status poll
  - Check ep+0x15C0 ("TEST" mode magic word)
"""
import struct
from ad7260s_laser_lab import AD7260SLab


def cf0(drv, sub, data_in_len=0, b2=0, b3=0, b4=0, b5=0, b6=0, b7=0, b8=0, b10=0, b11=0):
    cdb = [0xCF, 0x00, b2, b3, b4, b5, b6, b7, b8, sub, b10, b11]
    return drv.scsi(cdb, data_in_len=data_in_len)


def main():
    with AD7260SLab("E") as drv:
        # Check TEST mode magic at ep+0x15C0 (0x82A0 + 0x15C0 = 0x9860)
        magic = bytes(drv.read_sfr8(0x9860 + i) for i in range(4))
        print(f"Factory TEST magic @ 0x03FF9860 (ep+0x15C0): {magic!r} ({magic.hex()})")

        # Poll sub=0xF0
        st, sense, _ = cf0(drv, 0xF0)
        print(f"0xCF sub=0xF0 (Servo Mailbox Status): st={st} sense={[hex(x) for x in sense]}")

        # sub=0x04 (10 bytes)
        st, sense, d04 = cf0(drv, 0x04, data_in_len=10)
        print(f"0xCF sub=0x04 (10B Sensor Readout): st={st} sense={[hex(x) for x in sense]}")
        if st == 0:
            vals = struct.unpack(">5H", d04[:10])
            print(f"  raw={d04.hex()}  u16_be={vals} ({[hex(v) for v in vals]})")

        # sub=0x07 (70 bytes)
        st, sense, d07 = cf0(drv, 0x07, data_in_len=0x46)
        print(f"0xCF sub=0x07 (70B Calib Dump): st={st} sense={[hex(x) for x in sense]}")
        if st == 0:
            print(f"  first 32B: {d07[:32].hex()}")
            print(f"  next  38B: {d07[32:].hex()}")

        # sub=0x02 (369 bytes)
        st, sense, d02 = cf0(drv, 0x02, data_in_len=0x171)
        print(f"0xCF sub=0x02 (369B Full Servo/APC Telemetry): st={st} sense={[hex(x) for x in sense]}")
        if st == 0:
            nz = sum(1 for b in d02 if b != 0)
            print(f"  non-zero bytes: {nz}/{len(d02)}")
            for off in range(0, min(128, len(d02)), 16):
                chunk = d02[off:off+16]
                print(f"  +0x{off:03X}: {chunk.hex(' ')}")


if __name__ == "__main__":
    main()
