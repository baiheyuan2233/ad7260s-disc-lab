"""
Experiment 5: Live MC-10045 Built-In Optical/Servo ADC Oscilloscope (0xCF case 0, sub=0xE3)
Samples 16-bit hardware ADC channels (0x03FF4114 trigger, 0x03FF4108 busy, 0x03FF4118/411A data)
directly from the spinning Philips CD-R in E:.
"""
import struct
from ad7260s_laser_lab import AD7260SLab


def capture_scope(drv, mode, ch):
    # cdb[7] = ep+0x13EF = mode (1 or 2), cdb[8] = ep+0x13F0 = channel, cdb[9] = 0xE3
    cdb = [0xCF, 0x00, 0, 0, 0, 0, 0, mode, ch, 0xE3, 0, 0]
    st, sense, data = drv.scsi(cdb, data_in_len=0x204)
    if st != 0:
        raise RuntimeError(f"Scope(mode={mode}, ch={ch}) failed: st={st} sense={[hex(x) for x in sense]}")
    # Parse 128 32-bit words from offset 4..516 -> each word has two 16-bit ADC samples (hi=XOR 0x8000, lo=raw)
    samples_a = []
    samples_b = []
    for off in range(4, len(data) - 3, 4):
        w = struct.unpack(">I", data[off:off+4])[0]
        hi = ((w >> 16) & 0xFFFF) ^ 0x8000
        lo = w & 0xFFFF
        # Convert to signed 16-bit
        if hi >= 0x8000:
            hi -= 0x10000
        if lo >= 0x8000:
            lo -= 0x10000
        samples_a.append(hi)
        samples_b.append(lo)
    return data[:4], samples_a, samples_b


def ascii_sparkline(vals, width=64):
    chars = " .:-=+*#%@"
    mn, mx = min(vals), max(vals)
    span = mx - mn if mx != mn else 1
    out = []
    step = max(1, len(vals) // width)
    for i in range(0, min(len(vals), width * step), step):
        v = vals[i]
        idx = int((v - mn) / span * (len(chars) - 1))
        out.append(chars[max(0, min(len(chars) - 1, idx))])
    return "".join(out)


def main():
    with AD7260SLab("E") as drv:
        # Wake spindle & lock focus/tracking by reading LBA 1000
        drv.scsi([0x28, 0, 0, 0, 0x03, 0xE8, 0, 0, 1, 0], data_in_len=2048)

        print("=== MC-10045 Built-In Hardware ADC Oscilloscope (Live Spinning CD-R) ===")
        for mode, ch, label in [
            (2, 0, "ADC CH0 (0x80 -> 0x4118)"),
            (2, 1, "ADC CH1 (0x81 -> 0x4118)"),
            (2, 2, "ADC CH2 (0x82 -> 0x4118)"),
            (1, 2, "ADC CH3 (0x83 -> 0x4118)"),
            (1, 3, "ADC CH3 (0x83 -> 0x411A)"),
        ]:
            hdr, sa, sb = capture_scope(drv, mode, ch)
            mean_a = sum(sa) / len(sa)
            mean_b = sum(sb) / len(sb)
            print(f"\n[{label}] hdr={hdr.hex()}")
            print(f"  Sample A (128pts): min={min(sa):6d}  max={max(sa):6d}  mean={mean_a:8.1f}  pp={max(sa)-min(sa):5d}")
            print(f"  Wave A: |{ascii_sparkline(sa)}|")
            print(f"  Sample B (128pts): min={min(sb):6d}  max={max(sb):6d}  mean={mean_b:8.1f}  pp={max(sb)-min(sb):5d}")


if __name__ == "__main__":
    main()
