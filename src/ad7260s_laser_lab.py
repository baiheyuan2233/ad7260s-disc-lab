"""
Sony Optiarc AD-7260S (1.61 / NEC MC-10045) Laser Power (NEC-VariRec) & Servo Hardware Lab
Zero-flash live hardware control via NEC vendor SCSI commands 0xCE & 0xCF.

SAFETY WARNING: AD-7260S contains Class 3B 650nm red & 780nm IR lasers.
Never look into the lens when powered with cover open.
"""
import argparse
import struct
from ad7260s_ctl import AD7260S

EP = 0x82A0


class AD7260SLab(AD7260S):
    def read_dsp16(self, addr16):
        """0xCE sub=2 (read): 16-bit internal MC-10045 DSP/servo register read (FUN_0015dce6)"""
        st, sense, d = self.scsi([0xCE, 0, 0x12, (addr16 >> 8) & 0xFF, addr16 & 0xFF, 0, 0, 0, 0, 0, 0, 0], data_in_len=2)
        if st != 0:
            raise RuntimeError(f"read_dsp16(0x{addr16:04X}) failed: st={st} sense={sense}")
        return (d[0] << 8) | d[1]

    def write_dsp16(self, addr16, val16):
        """0xCE sub=2 (write): 16-bit internal MC-10045 DSP/servo register write (FUN_0015db12)"""
        st, sense, _ = self.scsi([
            0xCE, 0, 0x02,
            (addr16 >> 8) & 0xFF, addr16 & 0xFF,
            (val16 >> 8) & 0xFF, val16 & 0xFF,
            0, 0, 0, 0, 0
        ])
        if st != 0:
            raise RuntimeError(f"write_dsp16(0x{addr16:04X}) failed: st={st} sense={sense}")

    def read_ldd_serial(self):
        """0xCE sub=3 (read): external serial LDD / Servo IC register read (FUN_0017a93e)"""
        st, sense, d = self.scsi([0xCE, 0, 0x13, 0, 0, 0, 0, 0, 0, 0, 0, 0], data_in_len=2)
        if st != 0:
            raise RuntimeError(f"read_ldd_serial failed: st={st} sense={sense}")
        return d[0]

    def set_varirec_offset(self, offset_s16, param=5, immediate=True):
        """
        0xCF case 0, sub=0xEE (FUN_0008587a):
          param=5 : Laser Write Power Offset (NEC-VariRec -> writes 0x03FF4E46 / 0x03FF4E48)
          param=7 : Laser Read/Erase Power Offset (writes 0x03FF4E44 / 0x03FF4E45)
          param=0 : DSP Servo Gain/Offset Group A (0x21 / 0x121)
          param=2 : DSP Servo Gain/Offset Group B (0x01 / 0x101)
        """
        val = offset_s16 & 0xFFFF
        cdb2 = 0x80 if immediate else 0x00
        cdb = [0xCF, 0x00, cdb2, 0, 0, 0, 0, (val >> 8) & 0xFF, val & 0xFF, 0xEE, param & 0xFF, 0]
        return self.scsi(cdb)


    def read_telemetry(self):
        """0xCF case 0, sub=0x02 (FUN_0008aaa4): 369-byte factory servo/APC/OPC telemetry dump"""
        st, sense, d = self.scsi([0xCF, 0x00, 0, 0, 0, 0, 0, 0, 0, 0x02, 0, 0], data_in_len=0x171)
        if st != 0:
            raise RuntimeError(f"read_telemetry failed: st={st} sense={sense}")
        return d

    def capture_adc_scope(self, ch=0):
        """0xCF case 0, sub=0xE3 (FUN_00086bb8): 128-point live 16-bit hardware servo ADC oscilloscope (ch=0 FE, ch=1 TE)"""
        if ch not in (0, 1):
            raise ValueError("Safe verified ADC oscilloscope channels are 0 (FE) and 1 (TE)")
        st, sense, data = self.scsi([0xCF, 0x00, 0, 0, 0, 0, 0, 2, ch, 0xE3, 0, 0], data_in_len=0x204)
        if st != 0:
            raise RuntimeError(f"capture_adc_scope(ch={ch}) failed: st={st} sense={sense}")
        samples = []
        for off in range(4, len(data) - 3, 4):
            w = struct.unpack(">I", data[off:off+4])[0]
            hi = ((w >> 16) & 0xFFFF) ^ 0x8000
            if hi >= 0x8000:
                hi -= 0x10000
            samples.append(hi)
        return samples


def _sparkline(vals, width=64):
    chars = " .:-=+*#%@"
    mn, mx = min(vals), max(vals)
    span = mx - mn if mx != mn else 1
    step = max(1, len(vals) // width)
    out = []
    for i in range(0, min(len(vals), width * step), step):
        idx = int((vals[i] - mn) / span * (len(chars) - 1))
        out.append(chars[max(0, min(len(chars) - 1, idx))])
    return "".join(out)


def main():
    ap = argparse.ArgumentParser(description="AD-7260S Laser Power (NEC-VariRec) & Servo Hardware Lab")
    ap.add_argument("--drive", default="E")
    ap.add_argument("--read-power", action="store_true", help="Read live Laser Power DACs & DSP Servo Gain registers")
    ap.add_argument("--varirec", type=int, default=None, help="Set NEC-VariRec laser write power offset (-32..+32 safe range)")
    ap.add_argument("--dump-hwregs", type=str, default=None, help="Dump full 4KB optical/servo hwreg bank (0x03FF4000..4FFF) to file")
    ap.add_argument("--read-dsp", type=lambda x: int(x, 0), default=None, help="Read 16-bit DSP register (hex, e.g. 0x21)")
    ap.add_argument("--seek", type=int, default=None, help="Move sled stepper to target LBA via SEEK(10)")
    ap.add_argument("--status", action="store_true", help="Show live decoded servo/MSF/spindle/power hardware status")
    ap.add_argument("--telemetry", action="store_true", help="Read 0xCF sub=0x02 factory APC/OPC/Temp telemetry")
    ap.add_argument("--scope", action="store_true", help="Capture live 16-bit Focus/Tracking Error ADC waveforms (0xCF sub=0xE3)")
    args = ap.parse_args()

    with AD7260SLab(args.drive) as drv:
        if args.status:
            msf_f = drv.read_sfr8(0x404C)
            msf_s = drv.read_sfr8(0x404D)
            msf_m = drv.read_sfr8(0x404E)
            fg_lo = drv.read_sfr8(0x43CC)
            fg_hi = drv.read_sfr8(0x43CD)
            pwr_ctl = drv.read_sfr8(0x4F00)
            wdac = drv.read_sfr8(0x4E46)
            rdac = drv.read_sfr8(0x4E44)
            print("=== MC-10045 Live Decoded Hardware Status ===")
            print(f"  Optical Head MSF (BCD 0x404E:4D:4C) : {msf_m:02X}:{msf_s:02X}:{msf_f:02X}")
            print(f"  Spindle FG/Speed (0x43CD:43CC)      : 0x{(fg_hi << 8) | fg_lo:04X} ({'SPINNING' if (fg_hi or fg_lo) else 'STOPPED'})")
            print(f"  Servo Power Ctrl (0x4F00)           : 0x{pwr_ctl:02X} ({'STANDBY' if (pwr_ctl & 1) else 'ACTIVE'})")
            print(f"  Laser Write DAC  (0x4E46)           : 0x{wdac:02X} ({wdac})")
            print(f"  Laser Read DAC   (0x4E44)           : 0x{rdac:02X} ({rdac})")

        if args.telemetry:
            d = drv.read_telemetry()
            adc0 = struct.unpack(">H", d[2:4])[0]
            wdac = d[5]
            temp_c = d[10]
            opc_curve = [struct.unpack(">H", d[off:off+2])[0] for off in range(0x2A, 0x40, 2)]
            print("=== 0xCF sub=0x02 Factory Servo/APC/OPC Telemetry ===")
            print(f"  Internal Sensor Temp (+0x0A) : {temp_c} C (0x{temp_c:02X})")
            print(f"  Servo/Optical ADC    (+0x02) : {adc0} (0x{adc0:04X})")
            print(f"  Active Write DAC     (+0x05) : {wdac} (0x{wdac:02X})")
            print(f"  11-pt OPC Curve (+0x2A..3F)  : {opc_curve}")

        if args.scope:
            # Ensure disc is spinning/locked
            drv.scsi([0x28, 0, 0, 0, 0x03, 0xE8, 0, 0, 1, 0], data_in_len=2048)
            print("=== 0xCF sub=0xE3 Live 16-bit Servo ADC Oscilloscope ===")
            for ch, name in [(0, "CH0 (Focus Error / 0x80)"), (1, "CH1 (Tracking Error / 0x81)")]:
                s = drv.capture_adc_scope(ch)
                print(f"  {name}: min={min(s):6d} max={max(s):6d} pp={max(s)-min(s):5d} mean={sum(s)/len(s):7.1f}")
                print(f"    |{_sparkline(s)}|")

        if args.read_power or (args.varirec is None and args.dump_hwregs is None and args.read_dsp is None and args.seek is None and not args.status and not args.telemetry and not args.scope):
            print("=== MC-10045 Live Laser Power DAC Registers (0x03FF4E44..4E4A) ===")
            r44 = drv.read_sfr8(0x4E44)
            r45 = drv.read_sfr8(0x4E45)
            r46 = drv.read_sfr8(0x4E46)
            r47 = drv.read_sfr8(0x4E47)
            r48 = drv.read_sfr8(0x4E48)
            r9a = drv.read_sfr8(0x4E9A)
            print(f"  0x03FF4E44 (Read/Erase DAC 0) : 0x{r44:02X} ({r44})")
            print(f"  0x03FF4E45 (Read/Erase DAC 1) : 0x{r45:02X} ({r45})")
            print(f"  0x03FF4E46 (Write Power DAC 0): 0x{r46:02X} ({r46})")
            print(f"  0x03FF4E47 (Write Power DAC 1): 0x{r47:02X} ({r47})")
            print(f"  0x03FF4E48 (Write Power DAC 2): 0x{r48:02X} ({r48})")
            print(f"  0x03FF4E9A (LDD Aux DAC)      : 0x{r9a:02X} ({r9a})")

            print("\n=== MC-10045 Live DSP Servo Registers (0xCE sub=2) ===")
            for reg, label in [(0x0001, "Servo Loop B0"), (0x0101, "Servo Loop B1"), (0x0021, "Servo Loop A0"), (0x0121, "Servo Loop A1")]:
                v = drv.read_dsp16(reg)
                print(f"  DSP[0x{reg:04X}] ({label}): 0x{v:04X} ({v})")

            ldd = drv.read_ldd_serial()
            print(f"\n=== External Serial LDD Status (0xCE sub=3): 0x{ldd:02X} ===")

        if args.varirec is not None:
            if not (-32 <= args.varirec <= 32):
                raise ValueError("Safety clamp: keep --varirec within [-32, +32] to avoid overdriving the laser diode!")
            st, sense, _ = drv.set_varirec_offset(args.varirec, param=5, immediate=True)
            print(f"Set NEC-VariRec Write Power Offset = {args.varirec:+d}: st={st}, sense={[hex(x) for x in sense]}")
            print(f"  Readback 0x03FF4E46=0x{drv.read_sfr8(0x4E46):02X}, 0x03FF4E48=0x{drv.read_sfr8(0x4E48):02X}")

        if args.dump_hwregs:
            st, sense, data = drv.read_hwreg_bulk(0, 4096)
            if st != 0:
                raise RuntimeError(f"dump_hwregs failed: st={st} sense={sense}")
            with open(args.dump_hwregs, "wb") as f:
                f.write(data)
            print(f"Dumped {len(data)} bytes of 0x03FF4000..0x03FF4FFF to {args.dump_hwregs}")

        if args.read_dsp is not None:
            v = drv.read_dsp16(args.read_dsp)
            print(f"DSP[0x{args.read_dsp:04X}] = 0x{v:04X} ({v})")

        if args.seek is not None:
            lba = args.seek
            st, sense, _ = drv.scsi([0x2B, 0, (lba >> 24) & 0xFF, (lba >> 16) & 0xFF, (lba >> 8) & 0xFF, lba & 0xFF, 0, 0, 0, 0])
            print(f"SEEK(10) LBA={lba}: st={st}, sense={[hex(x) for x in sense]}")


if __name__ == "__main__":
    main()
