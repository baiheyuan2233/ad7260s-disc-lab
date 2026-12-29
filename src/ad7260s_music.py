"""
Sony Optiarc AD-7260S Sled-Stepper Acoustic Music Player
Uses safe standard SCSI SEEK(10) (0x2B) commands across calibrated LBA distances
to drive the optical pickup sled stepper motor in rhythmic melodies.

Requires any readable CD/DVD loaded in the drive (read-only, zero writing).
"""
import argparse
import struct
import time
from ad7260s_ctl import AD7260S


def seek_lba(drv, lba):
    lba = int(lba)
    return drv.scsi([
        0x2B, 0,
        (lba >> 24) & 0xFF, (lba >> 16) & 0xFF, (lba >> 8) & 0xFF, lba & 0xFF,
        0, 0, 0, 0,
    ])


def get_max_lba(drv):
    st, sense, cap = drv.scsi([0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0], data_in_len=8)
    if st == 0 and len(cap) >= 4:
        return struct.unpack(">I", cap[:4])[0]
    return 100000


def play_note(drv, base_lba, max_lba, hop, duration_s):
    """
    Oscillate the sled stepper across `hop` LBAs for `duration_s` seconds.
    Larger hop = longer stepper burst (lower/deeper pitch), smaller hop = faster rapid tick (higher pitch).
    hop == 0 means rest (silence).
    """
    t_end = time.perf_counter() + duration_s
    if hop <= 0:
        time.sleep(duration_s)
        return
    hi = min(max_lba - 16, base_lba + hop)
    lo = max(0, base_lba)
    toggle = False
    while time.perf_counter() < t_end:
        target = hi if toggle else lo
        seek_lba(drv, target)
        toggle = not toggle
        # Tiny breath so USB-SATA bridge stays responsive
        if time.perf_counter() + 0.004 < t_end:
            time.sleep(0.004)


# Pitch-to-hop mapping (calibrated for CD-R ~340k LBA: smaller hop = brighter/faster cadence, larger = deeper buzz)
NOTE_HOPS = {
    "R":  0,
    "C4": 95000,
    "D4": 75000,
    "E4": 58000,
    "F4": 45000,
    "G4": 32000,
    "A4": 20000,
    "B4": 12000,
    "C5": 7000,
    "D5": 4000,
    "E5": 2200,
    "F5": 1200,
    "G5": 600,
}

SONGS = {
    # Super Mario Bros Overworld opening riff
    "mario": [
        ("E5", 0.14), ("R", 0.04), ("E5", 0.14), ("R", 0.16), ("E5", 0.14), ("R", 0.16),
        ("C5", 0.14), ("R", 0.04), ("E5", 0.22), ("R", 0.12),
        ("G5", 0.28), ("R", 0.26), ("G4", 0.28), ("R", 0.20),
    ],
    # Star Wars Imperial March opening motif
    "imperial": [
        ("A4", 0.36), ("R", 0.08), ("A4", 0.36), ("R", 0.08), ("A4", 0.36), ("R", 0.08),
        ("F4", 0.26), ("R", 0.05), ("C5", 0.12), ("R", 0.05),
        ("A4", 0.36), ("R", 0.08), ("F4", 0.26), ("R", 0.05), ("C5", 0.12), ("R", 0.05),
        ("A4", 0.60), ("R", 0.15),
    ],
    # Twinkle Twinkle Little Star
    "twinkle": [
        ("C4", 0.22), ("R", 0.06), ("C4", 0.22), ("R", 0.06),
        ("G4", 0.22), ("R", 0.06), ("G4", 0.22), ("R", 0.06),
        ("A4", 0.22), ("R", 0.06), ("A4", 0.22), ("R", 0.06),
        ("G4", 0.45), ("R", 0.10),
    ],
}


def main():
    ap = argparse.ArgumentParser(description="AD-7260S Sled-Stepper Music Player")
    ap.add_argument("--drive", default="E")
    ap.add_argument("--song", choices=list(SONGS.keys()) + ["bench"], default="imperial")
    args = ap.parse_args()

    with AD7260S(args.drive) as drv:
        st, sense, _ = drv.scsi([0x00, 0, 0, 0, 0, 0])
        if st != 0:
            raise RuntimeError(f"Drive {args.drive}: not ready (st={st}, sense={[hex(x) for x in sense]}). Please insert a disc.")
        max_lba = get_max_lba(drv)
        print(f"Drive {args.drive}: ready, max_lba={max_lba}")

        # Spin up & park at LBA 1000
        seek_lba(drv, 1000)

        if args.song == "bench":
            print("Benchmarking SEEK(10) round-trip latency across hop sizes...")
            for hop in [600, 2200, 7000, 20000, 58000, 95000]:
                t0 = time.perf_counter()
                seek_lba(drv, 1000 + hop)
                seek_lba(drv, 1000)
                dt = (time.perf_counter() - t0) * 1000.0
                print(f"  hop={hop:6d} LBAs: 2x SEEK = {dt:6.1f} ms ({dt/2:5.1f} ms/seek)")
            return

        notes = SONGS[args.song]
        print(f"Playing '{args.song}' ({len(notes)} events) on {args.drive}: sled stepper...")
        base = 2000
        for note, dur in notes:
            hop = NOTE_HOPS[note]
            if hop > 0:
                print(f"  ♪ {note:2s} (hop={hop:5d}, {dur:.2f}s)")
            play_note(drv, base, max_lba, hop, dur)
        # Return sled to inner home
        seek_lba(drv, 0)
        print("Done!")


if __name__ == "__main__":
    main()
