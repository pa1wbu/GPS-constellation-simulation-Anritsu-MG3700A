#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
# Copyright (c) 2026, Wilko Bulte, PA1WBU
"""
rnx3to2gps.py - extract the GPS records from a RINEX 3.x (mixed or GPS-only)
navigation file and write them as a RINEX 2.11 GPS navigation file, the format
gps-sdr-sim's -e option was written for.
Version 1.1, 2026-11-25 (1.1: output named after the day with most records)

Typical source: BKG, no login needed
  https://igs.bkg.bund.de/root_ftp/IGS/BRDC/YYYY/DDD/
  BRDC00IGS_R_YYYYDDD0000_01D_MN.rnx.gz   (IGS merged, final for the day)
  BRDC00WRD_R_YYYYDDD0000_01D_MN.rnx.gz   (same idea, also fine)
Do NOT use the BRD400DLR_* file: that one is RINEX 4 with a different layout.

Usage:
  python3 rnx3to2gps.py BRDC00IGS_R_20263270000_01D_MN.rnx.gz [brdc3270.26n]
The input can be .gz or plain text. Default output name is brdcDDD0.YYn,
taken from the first GPS record's date.

Header items carried over (gps-sdr-sim uses them if present):
  IONOSPHERIC CORR GPSA/GPSB -> ION ALPHA / ION BETA
  TIME SYSTEM CORR GPUT      -> DELTA-UTC: A0,A1,T,W
  LEAP SECONDS               -> LEAP SECONDS
"""

__version__ = "1.1"
__date__ = "2026-11-25"

import gzip
import sys
from datetime import datetime, timezone


def fnum(s):
    """Parse a Fortran-style number ('D' or 'E' exponent; blank = 0)."""
    s = s.strip().replace("D", "E").replace("d", "e")
    return float(s) if s else 0.0


def d19(x):
    """19-character field, 12 decimals, D exponent (RINEX 2 D19.12 style)."""
    return f"{x:19.12E}".replace("E", "D")


def d12(x):
    return f"{x:12.4E}".replace("E", "D")


def open_text(path):
    if path.endswith(".gz"):
        return gzip.open(path, "rt", errors="replace")
    return open(path, "r", errors="replace")


def split_fields(text, start, n):
    """n consecutive 19-char fields starting at column 'start'."""
    text = text.ljust(start + 19 * n)
    return [fnum(text[start + 19 * i:start + 19 * (i + 1)]) for i in range(n)]


def main():
    if sys.argv[1:2] == ["--version"]:
        print(f"rnx3to2gps.py {__version__} ({__date__})")
        return
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    inpath = sys.argv[1]

    ion_a = ion_b = None
    utc = None
    leap = None
    version = None

    with open_text(inpath) as f:
        lines = f.read().splitlines()

    # ---- header ----
    i = 0
    for i, line in enumerate(lines):
        label = line[60:].strip()
        if label == "RINEX VERSION / TYPE":
            version = fnum(line[0:9])
        elif label == "IONOSPHERIC CORR":
            kind = line[0:4]
            vals = [fnum(line[5 + 12 * k:17 + 12 * k]) for k in range(4)]
            if kind == "GPSA":
                ion_a = vals
            elif kind == "GPSB":
                ion_b = vals
        elif label == "TIME SYSTEM CORR" and line[0:4] == "GPUT":
            utc = (fnum(line[5:22]), fnum(line[22:38]),
                   int(fnum(line[38:45])), int(fnum(line[45:50])))
        elif label == "LEAP SECONDS":
            leap = int(fnum(line[0:6]))
        elif label == "END OF HEADER":
            break
    else:
        sys.exit("No END OF HEADER found - not a RINEX file?")

    if version is None or not (3.0 <= version < 4.0):
        sys.exit(f"Expected RINEX 3.x navigation, found version {version}. "
                 "(RINEX 4 files such as BRD400DLR_* are not supported.)")

    # ---- records: a new record starts with a non-blank first column ----
    records = []
    cur = None
    for line in lines[i + 1:]:
        if not line.strip():
            continue
        if line[0] != " ":
            if cur:
                records.append(cur)
            cur = [line]
        elif cur is not None:
            cur.append(line)
    if cur:
        records.append(cur)

    out_recs = []

    seen = set()
    for rec in records:
        if rec[0][0] != "G":
            continue
        if len(rec) < 8:
            print(f"Skipping short GPS record: {rec[0][:23]!r}", file=sys.stderr)
            continue
        h = rec[0]
        prn = int(h[1:3])
        yy, mo, dd, hh, mi, ss = (int(h[4:8]), int(h[9:11]), int(h[12:14]),
                                  int(h[15:17]), int(h[18:20]), int(h[21:23]))
        key = (prn, yy, mo, dd, hh, mi, ss, h[23:].strip())
        if key in seen:                       # drop exact duplicates
            continue
        seen.add(key)
        dt = datetime(yy, mo, dd, hh, mi, ss)
        clk = split_fields(h, 23, 3)
        orbit = [split_fields(rec[k], 4, 4) for k in range(1, 8)]
        out_recs.append((dt, prn, clk, orbit))

    if not out_recs:
        sys.exit("No GPS records found.")
    out_recs.sort(key=lambda r: (r[0], r[1]))

    if len(sys.argv) == 3:
        outpath = sys.argv[2]
    else:
        # name after the day holding most records (daily files also carry a
        # few ephemerides from just before midnight and just after)
        from collections import Counter
        day = Counter(r[0].date() for r in out_recs).most_common(1)[0][0]
        doy = day.timetuple().tm_yday
        outpath = f"brdc{doy:03d}0.{day.year % 100:02d}n"

    def hdr(content, label):
        return f"{content:<60}{label:<20}\n"

    with open(outpath, "w", newline="\n") as o:
        o.write(hdr("     2.11           N: GPS NAV DATA", "RINEX VERSION / TYPE"))
        o.write(hdr(f"{'rnx3to2gps ' + __version__:<20}{'':<20}"
                    f"{datetime.now(timezone.utc):%Y%m%d %H%M%S} UTC", "PGM / RUN BY / DATE"))
        if ion_a:
            o.write(hdr("  " + "".join(d12(v) for v in ion_a), "ION ALPHA"))
        if ion_b:
            o.write(hdr("  " + "".join(d12(v) for v in ion_b), "ION BETA"))
        if utc:
            o.write(hdr(f"   {d19(utc[0])}{d19(utc[1])}{utc[2]:9d}{utc[3]:9d}",
                        "DELTA-UTC: A0,A1,T,W"))
        if leap is not None:
            o.write(hdr(f"{leap:6d}", "LEAP SECONDS"))
        o.write(hdr("", "END OF HEADER"))
        for dt, prn, clk, orbit in out_recs:
            o.write(f"{prn:2d} {dt.year % 100:02d}{dt.month:3d}{dt.day:3d}"
                    f"{dt.hour:3d}{dt.minute:3d}{float(dt.second):5.1f}"
                    + "".join(d19(v) for v in clk) + "\n")
            for row in orbit:
                o.write("   " + "".join(d19(v) for v in row) + "\n")

    sats = sorted({r[1] for r in out_recs})
    print(f"Wrote {outpath}: {len(out_recs)} GPS ephemerides, "
          f"{len(sats)} satellites, from {out_recs[0][0]} to {out_recs[-1][0]}")
    if not (ion_a and ion_b):
        print("Note: no GPS ionospheric parameters in header "
              "(gps-sdr-sim copes; use its -i to disable iono anyway).")


if __name__ == "__main__":
    main()
