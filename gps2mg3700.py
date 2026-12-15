#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
# Copyright (c) 2026, Wilko Bulte, PA1WBU
r"""
gps2mg3700.py - one-shot GPS L1 C/A constellation pattern for the Anritsu MG3700A
Version 1.2.1, 2026-12-13 (1.2.1: public release, analysis-only --unsigned removed;
  1.2.0: RF setup after loading - routing, 1575.42 MHz, level;
  1.1.3: quiet polling; 1.1.2: DLL check; 1.1.1: truststore; 1.1.0: MakeWvFile)

The MG3700A only accepts patterns signed by Anritsu software. Two ways:

  1. One command, with Anritsu's MakeWvFile.exe + MG37WP06.dll (embedded in
     app note MG3700A-E-F-11, from the Anritsu support website; registration
     required) next to this script:
       python gps2mg3700.py --duration 100 --gpssim .\gps-sdr-sim.exe --name GPS100 --load
     ephemeris -> RINEX 2 -> gps-sdr-sim -> scale (RMS 1500) -> MakeWvFile
     -> FTP to /hdd0/PACKAGE/<package>/ -> LDPAT + PAT -> verified with PAT?
     -> only that memory routed to the modulator, 1575.42 MHz, -110 dBm
        (--freq, --level; RF output left as is unless --rf on)

  2. Without MakeWvFile: --csv, convert the CSV with IQproducer Convert
     (ASCII1, normalizing OFF), then  --upload <path>\GPS100.wvi --load

Default position: Neeltje Jans, Oosterscheldekering.
Needs Python 3.10+, numpy and (recommended) truststore. See --help for all options.

The .wvi/.wvd format was worked out from IQproducer 18.00 Convert output.
FTP target /hdd0/PACKAGE/<package>; remote control on TCP 49153. The load/
select commands (LDPAT?, LDPAT, ESR2? polling, PAT) are as captured from
IQproducer's Transfer & Setting wizard, firmware 2.09.
"""

__version__ = "1.2.1"
__date__ = "2026-12-13"

import argparse
import ftplib
import glob
import gzip
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

import numpy as np

BKG_URL = "https://igs.bkg.bund.de/root_ftp/IGS/BRDC/{y}/{doy:03d}/"
BKG_FILES = ("BRDC00IGS_R_{y}{doy:03d}0000_01D_MN.rnx.gz",
             "BRDC00WRD_R_{y}{doy:03d}0000_01D_MN.rnx.gz")
TARGET_RMS = 1500          # 14.8 dB headroom; real gps-sdr-sim peaks reach 14.0 dB
FULL_SCALE = 8191
CHUNK = 8 * 1024 * 1024    # complex samples per processing chunk
# ARB memory, as reported by the instrument (WMSPC? -> 1073741824 bytes per
# memory with the memory option); 4 bytes per sample.
MEM_ONE_OPT = 2 ** 28      # samples in memory A or B (option installed)
MEM_ONE_STD = 2 ** 27      # samples in memory A or B (standard)



def mem_limit(args):
    one = MEM_ONE_STD if args.std_memory else MEM_ONE_OPT
    return 2 * one if args.long else one


def step(msg):
    print(f"\n=== {msg}")


# --------------------------------------------------------------------------
# 1. ephemeris
# --------------------------------------------------------------------------
_TLS_NOTE_SHOWN = False


def tls_context():
    """Verify certificates through the OS (Windows certificate store, including
    fetching missing intermediates) when the 'truststore' package is installed;
    otherwise Python's default verification. Verification is never disabled."""
    import ssl
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        return ssl.create_default_context()


def download_bkg(workdir, day):
    """Fetch the IGS merged nav file for 'day' (date). Returns path or None."""
    doy = day.timetuple().tm_yday
    for tmpl in BKG_FILES:
        name = tmpl.format(y=day.year, doy=doy)
        url = BKG_URL.format(y=day.year, doy=doy) + name
        dest = os.path.join(workdir, name)
        if os.path.exists(dest):
            print(f"Already downloaded: {name}")
            return dest
        print(f"Trying {url}")
        try:
            with urllib.request.urlopen(url, timeout=60, context=tls_context()) as r, \
                    open(dest + ".part", "wb") as f:
                shutil.copyfileobj(r, f)
            os.replace(dest + ".part", dest)
            print(f"Downloaded {name} ({os.path.getsize(dest) // 1024} KiB)")
            return dest
        except Exception as e:                      # 404 before ~09 UTC etc.
            print(f"  not available: {e}")
            if os.path.exists(dest + ".part"):
                os.remove(dest + ".part")
            if "CERTIFICATE_VERIFY_FAILED" in str(e):
                global _TLS_NOTE_SHOWN
                if not _TLS_NOTE_SHOWN:
                    _TLS_NOTE_SHOWN = True
                    print("  -> Python cannot verify the server certificate. Fix: "
                          "'pip install truststore' (verifies via the Windows certificate "
                          "store), or download the file in a browser and pass --eph FILE.")
                return None                          # same failure for every file
    return None


def find_or_get_ephemeris(args):
    if args.eph:
        return args.eph
    local = sorted(glob.glob(os.path.join(args.workdir, "brdc[0-9][0-9][0-9]0.[0-9][0-9]n")),
                   key=lambda p: (p[-3:-1], p[-8:-5]))   # sort by YY, DDD
    if local:
        print(f"Using existing ephemeris {os.path.basename(local[-1])}")
        return local[-1]
    today = datetime.now(timezone.utc).date()
    for back in (1, 2, 3):          # yesterday first; final file appears ~09 UTC
        p = download_bkg(args.workdir, today - timedelta(days=back))
        if p:
            return p
        if _TLS_NOTE_SHOWN:
            break
    sys.exit("Could not download an ephemeris from BKG; use --eph FILE.")


# --------------------------------------------------------------------------
# 2. RINEX 3 -> RINEX 2.11 GPS
# --------------------------------------------------------------------------
def _f(s):
    s = s.strip().replace("D", "E").replace("d", "e")
    return float(s) if s else 0.0


def _d19(x):
    return f"{x:19.12E}".replace("E", "D")


def _d12(x):
    return f"{x:12.4E}".replace("E", "D")


def _fields(text, start, n):
    text = text.ljust(start + 19 * n)
    return [_f(text[start + 19 * i:start + 19 * (i + 1)]) for i in range(n)]


def _open_text(path):
    return gzip.open(path, "rt", errors="replace") if path.endswith(".gz") \
        else open(path, "r", errors="replace")


def rinex_version(path):
    with _open_text(path) as f:
        first = f.readline()
    if "RINEX VERSION / TYPE" not in first:
        sys.exit(f"{path}: not a RINEX file")
    return _f(first[0:9])


def rnx3_to_rnx2_gps(inpath, workdir):
    with _open_text(inpath) as f:
        lines = f.read().splitlines()
    ion_a = ion_b = utc = leap = version = None
    hdr_end = None
    for i, line in enumerate(lines):
        label = line[60:].strip()
        if label == "RINEX VERSION / TYPE":
            version = _f(line[0:9])
        elif label == "IONOSPHERIC CORR":
            vals = [_f(line[5 + 12 * k:17 + 12 * k]) for k in range(4)]
            if line[0:4] == "GPSA":
                ion_a = vals
            elif line[0:4] == "GPSB":
                ion_b = vals
        elif label == "TIME SYSTEM CORR" and line[0:4] == "GPUT":
            utc = (_f(line[5:22]), _f(line[22:38]),
                   int(_f(line[38:45])), int(_f(line[45:50])))
        elif label == "LEAP SECONDS":
            leap = int(_f(line[0:6]))
        elif label == "END OF HEADER":
            hdr_end = i
            break
    if hdr_end is None or version is None or not 3.0 <= version < 4.0:
        sys.exit(f"{inpath}: expected RINEX 3.x nav (got {version}). "
                 "RINEX 4 (BRD400DLR_*) is not supported.")

    records, cur = [], None
    for line in lines[hdr_end + 1:]:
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

    out, seen = [], set()
    for rec in records:
        if rec[0][0] != "G" or len(rec) < 8:
            continue
        h = rec[0]
        key = (h[:23], h[23:].strip())
        if key in seen:
            continue
        seen.add(key)
        dt = datetime(int(h[4:8]), int(h[9:11]), int(h[12:14]),
                      int(h[15:17]), int(h[18:20]), int(h[21:23]))
        out.append((dt, int(h[1:3]), _fields(h, 23, 3),
                    [_fields(rec[k], 4, 4) for k in range(1, 8)]))
    if not out:
        sys.exit("No GPS records in ephemeris file.")
    out.sort(key=lambda r: (r[0], r[1]))

    day = Counter(r[0].date() for r in out).most_common(1)[0][0]
    outpath = os.path.join(workdir, f"brdc{day.timetuple().tm_yday:03d}0."
                                    f"{day.year % 100:02d}n")

    def hl(content, label):
        return f"{content:<60}{label:<20}\n"

    with open(outpath, "w", newline="\n") as o:
        o.write(hl("     2.11           N: GPS NAV DATA", "RINEX VERSION / TYPE"))
        o.write(hl(f"{'gps2mg3700 ' + __version__:<20}{'':<20}"
                   f"{datetime.now(timezone.utc):%Y%m%d %H%M%S} UTC", "PGM / RUN BY / DATE"))
        if ion_a:
            o.write(hl("  " + "".join(_d12(v) for v in ion_a), "ION ALPHA"))
        if ion_b:
            o.write(hl("  " + "".join(_d12(v) for v in ion_b), "ION BETA"))
        if utc:
            o.write(hl(f"   {_d19(utc[0])}{_d19(utc[1])}{utc[2]:9d}{utc[3]:9d}",
                       "DELTA-UTC: A0,A1,T,W"))
        if leap is not None:
            o.write(hl(f"{leap:6d}", "LEAP SECONDS"))
        o.write(hl("", "END OF HEADER"))
        for dt, prn, clk, orbit in out:
            o.write(f"{prn:2d} {dt.year % 100:02d}{dt.month:3d}{dt.day:3d}"
                    f"{dt.hour:3d}{dt.minute:3d}{float(dt.second):5.1f}"
                    + "".join(_d19(v) for v in clk) + "\n")
            for row in orbit:
                o.write("   " + "".join(_d19(v) for v in row) + "\n")
    print(f"Wrote {os.path.basename(outpath)}: {len(out)} ephemerides, "
          f"{len({r[1] for r in out})} satellites, day {day}")
    return outpath


def ensure_rinex2(path, workdir):
    v = rinex_version(path)
    if 2.0 <= v < 3.0:
        if path.endswith(".gz"):
            plain = os.path.join(workdir, os.path.basename(path)[:-3])
            with gzip.open(path, "rb") as i, open(plain, "wb") as o:
                shutil.copyfileobj(i, o)
            return plain
        return path
    return rnx3_to_rnx2_gps(path, workdir)


# --------------------------------------------------------------------------
# 3. gps-sdr-sim
# --------------------------------------------------------------------------
def run_gpssim(args, eph, binpath):
    cmd = [args.gpssim, "-e", eph, "-l", args.pos,
           "-s", str(int(args.rate)), "-b", "16",
           "-d", str(args.duration), "-o", binpath]
    if args.T:
        cmd += ["-T", args.T]
    elif args.t:
        cmd += ["-t", args.t]
    if args.no_iono:
        cmd.append("-i")
    cmd += args.gpssim_extra
    print("Running:", " ".join(f'"{c}"' if " " in c else c for c in cmd))
    r = subprocess.run(cmd)
    if r.returncode != 0 or not os.path.exists(binpath):
        sys.exit(f"gps-sdr-sim failed (exit code {r.returncode}).")


# --------------------------------------------------------------------------
# 4+5. scale and sign with Anritsu MakeWvFile (or write a CSV for Convert)
# --------------------------------------------------------------------------
MAKEWV_ERRORS = {16: "file writing failure", 23: "bad Pattern Name",
                 24: "bad Package name", 25: "bad Sampling Rate",
                 64: ".wvd open failure", 65: ".wvi open failure",
                 66: "binary data file open failure", 67: "parameter file open failure",
                 3221225781: "a DLL was not found (MG37WP06.dll next to MakeWvFile.exe?)",
                 -1073741515: "a DLL was not found (MG37WP06.dll next to MakeWvFile.exe?)"}


def find_makewv(args):
    """--makewv PATH, else MakeWvFile.exe next to this script or on PATH.
    Also checks that MG37WP06.dll sits next to it (MakeWvFile cannot run without)."""
    exe = _find_makewv_exe(args)
    if exe and not os.path.isfile(os.path.join(os.path.dirname(exe), "MG37WP06.dll")):
        sys.exit(f"Found {exe} but not MG37WP06.dll next to it. Copy the DLL from the "
                 "same Anritsu kit into that folder.")
    return exe


def _find_makewv_exe(args):
    if args.makewv:
        exe = shutil.which(args.makewv) or (args.makewv if os.path.isfile(args.makewv) else None)
        if not exe:
            sys.exit(f"--makewv: cannot find {args.makewv!r}")
        return os.path.abspath(exe)
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "MakeWvFile.exe")
    if os.path.isfile(here):
        return here
    exe = shutil.which("MakeWvFile")
    return os.path.abspath(exe) if exe else None


def make_signed(binpath, outdir, args, makewv):
    """Scale, write MakeWvFile input, run Anritsu MakeWvFile -> signed .wvi/.wvd.

    Input format per Anritsu MG3700A-E-F-11 (slides 78-85) and its sample
    convandtranstool.m: parameter text file + binary file of 6 bytes/sample:
    I int16 LE, Q int16 LE, 1 byte event markers, 1 byte RF gate. Both last
    bytes are 1, as in Anritsu's own example (gate on, marker 1 high).
    """
    iq = np.memmap(binpath, dtype="<i2", mode="r").reshape(-1, 2)
    n = iq.shape[0]
    limit = mem_limit(args)
    print(f"{n:,} samples = {n / args.rate:.2f} s")
    if n > limit:
        sys.exit(f"Too long for ARB memory ({n:,} > {limit:,} samples).")
    msq = 0.0
    for s0 in range(0, n, CHUNK):
        c = iq[s0:s0 + CHUNK].astype(np.float64)
        msq += ((c[:, 0] ** 2 + c[:, 1] ** 2) / 2.0).sum()
    gain = TARGET_RMS / (msq / n) ** 0.5

    raw = os.path.join(outdir, "wave_raw.dat")
    clipped = 0
    with open(raw, "wb") as f:
        for s0 in range(0, n, CHUNK):
            c = np.rint(iq[s0:s0 + CHUNK].astype(np.float64) * gain)
            clipped += int((np.abs(c) > FULL_SCALE).any(axis=1).sum())
            np.clip(c, -8192, FULL_SCALE, out=c)
            o = np.empty((c.shape[0], 3), dtype="<i2")
            o[:, :2] = c
            o[:, 2] = 0x0101                   # bytes 01 01: markers, RF gate
            o.tofile(f)
    del iq
    print(f"Scaled to RMS {TARGET_RMS}"
          + (f"; WARNING {clipped:,} samples clipped" if clipped else "; no clipping"))

    info = os.path.join(outdir, "wave_info.dat")
    rate = f"{args.rate:.3f}".rstrip("0").rstrip(".")
    with open(info, "w", newline="\n") as f:  # as Anritsu's sample writes it
        f.write("[Wave Info]\n")
        f.write("Soft Type = MX3700\n")
        f.write(f"Package = {args.package}\n")
        f.write(f"Pattern Name = {args.name}\n")
        f.write(f"Sampling Rate = {rate}Hz\n")
        # WVI RMS Value left out: MakeWvFile then takes the RMS from the data

    for ext in ("wvi", "wvd"):                # never pick up a stale result
        old = os.path.join(outdir, f"{args.name}.{ext}")
        if os.path.exists(old):
            os.remove(old)
    t0 = time.time()
    cmd = [makewv, os.path.abspath(info), os.path.abspath(raw)]
    print("Running:", " ".join(f'"{c}"' for c in cmd))
    r = subprocess.run(cmd, cwd=outdir)
    if r.returncode != 0:
        sys.exit(f"MakeWvFile failed: code {r.returncode} "
                 f"({MAKEWV_ERRORS.get(r.returncode, 'unknown error')})")
    found = {}
    for ext in ("wvi", "wvd"):
        cands = [p for p in glob.glob(os.path.join(outdir, "**", f"{args.name}.{ext}"),
                                      recursive=True) if os.path.getmtime(p) >= t0 - 5]
        if not cands:
            sys.exit(f"MakeWvFile reported success but {args.name}.{ext} was not "
                     f"found under {outdir}.")
        found[ext] = cands[0]
    if not args.keep:
        os.remove(raw)
        os.remove(info)
    print(f"Made {found['wvi']}\n     {found['wvd']} "
          f"({os.path.getsize(found['wvd']) / 2**20:.1f} MiB) in {time.time() - t0:.0f} s")
    return found["wvi"], found["wvd"]


def write_csv(binpath, outdir, args):
    """ASCII1 for IQproducer Convert: 'I,Q' per line, CRLF, scaled 14-bit integers."""
    iq = np.memmap(binpath, dtype="<i2", mode="r").reshape(-1, 2)
    n = iq.shape[0]
    limit = mem_limit(args)
    print(f"{n:,} samples = {n / args.rate:.2f} s")
    if n > limit:
        sys.exit(f"Too long for ARB memory ({n:,} > {limit:,} samples).")
    msq = 0.0
    for s in range(0, n, CHUNK):
        c = iq[s:s + CHUNK].astype(np.float64)
        msq += ((c[:, 0] ** 2 + c[:, 1] ** 2) / 2.0).sum()
    gain = TARGET_RMS / (msq / n) ** 0.5
    path = os.path.join(outdir, f"{args.name}.csv")
    clipped = 0
    with open(path, "w", newline="") as f:
        f.write(f"# {args.name}  {args.rate:.3f} Hz  RMS {TARGET_RMS}  (IQproducer Convert ASCII1)  "
                f"gps2mg3700.py {__version__}, written {datetime.now():%Y-%m-%d %H:%M}\r\n")
        for s in range(0, n, CHUNK // 8):
            c = np.rint(iq[s:s + CHUNK // 8].astype(np.float64) * gain)
            clipped += int((np.abs(c) > FULL_SCALE).any(axis=1).sum())
            np.clip(c, -8192, FULL_SCALE, out=c)
            v = c.astype(np.int32)
            f.write("\r\n".join(f"{a},{b}" for a, b in v.tolist()) + "\r\n")
    del iq
    print(f"Wrote {path} ({os.path.getsize(path) / 2**20:.0f} MiB)"
          + (f"; WARNING {clipped:,} samples clipped" if clipped else "; no clipping"))
    print(f"Convert it with IQproducer Convert (ASCII1, sampling rate {args.rate:.3f} Hz,\n"
          f"normalizing OFF to keep RMS {TARGET_RMS}), then:\n"
          f"  python gps2mg3700.py --upload <export path>\\{args.name}.wvi --load")
    return path


# --------------------------------------------------------------------------
# 6. FTP
# --------------------------------------------------------------------------
def ftp_upload(args, files):
    print(f"FTP to {args.host} as '{args.ftp_user}'")
    with ftplib.FTP(timeout=60) as ftp:
        ftp.connect(args.host, args.ftp_port)
        ftp.login(args.ftp_user, args.ftp_pass or "")
        ftp.cwd("/hdd0/PACKAGE")         # absolute, as IQproducer does
        try:
            ftp.cwd(args.package)
        except ftplib.error_perm:
            ftp.mkd(args.package)
            ftp.cwd(args.package)
        for path in files:
            size = os.path.getsize(path)
            sent = [0, 0]

            def cb(block, size=size, sent=sent):
                sent[0] += len(block)
                pct = 100 * sent[0] // size
                if pct >= sent[1] + 10:
                    sent[1] = pct
                    print(f"  {os.path.basename(path)}: {pct} %")
            t = time.time()
            with open(path, "rb") as f:
                ftp.storbinary(f"STOR {os.path.basename(path)}", f,
                               blocksize=1 << 20, callback=cb)
            dt = max(time.time() - t, 1e-3)
            print(f"  sent {os.path.basename(path)}: {size / 2**20:.1f} MiB "
                  f"in {dt:.0f} s ({size / 2**20 / dt:.1f} MiB/s)")


# --------------------------------------------------------------------------
# 7. load into ARB memory and select
# --------------------------------------------------------------------------
class Inst:
    def __init__(self, host, port):
        self.s = socket.create_connection((host, port), timeout=10)
        self.buf = b""

    def write(self, cmd, quiet=False):
        if not quiet:
            print(f"  > {cmd}")
        self.s.sendall(cmd.encode() + b"\r\n")   # CR LF, as IQproducer sends
        time.sleep(0.010)          # IQproducer's 'Remote wait' of 10 ms

    def query(self, cmd, quiet=False):
        self.write(cmd, quiet)
        while b"\n" not in self.buf:
            chunk = self.s.recv(4096)
            if not chunk:
                raise ConnectionError("instrument closed the connection")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        ans = line.decode(errors="replace").strip()
        if not quiet:
            print(f"  < {ans}")
        return ans

    def close(self):
        self.s.close()


def load_pattern(args, wvd_bytes):
    print(f"Remote control {args.host}:{args.port}")
    inst = Inst(args.host, args.port)
    try:
        idn = inst.query("*IDN?")
        if "MG3700A" not in idn.upper():
            sys.exit(f"{args.host}:{args.port} is not an MG3700A ({idn!r}).")

        if args.long:
            mem = "LONG"                     # spans A+B; LDPAT LONG not yet verified
            print("NOTE: a LONG pattern replaces every pattern in memories A and B.")
        else:                                # WMSPC? -> free,free(contig?),total bytes
            mem = None
            for m in ("WMA", "WMB"):
                free = int(inst.query(f"WMSPC? {m}").split(",")[0])
                if free >= wvd_bytes:
                    mem = m
                    break
            if mem is None:
                sys.exit(f"Pattern ({wvd_bytes / 2**20:.0f} MiB) fits in neither "
                         "memory A nor B. Unload patterns on the instrument, "
                         "or use a shorter --duration.")

        ref = f'{mem},"{args.package}","{args.name}"'

        def checked(cmd):                    # command, then *ESR? as IQproducer does
            inst.write("*CLS")
            inst.write(cmd)
            esr = int(float(inst.query("*ESR?")))
            if esr & 0x3C:                   # query/device/execution/command error
                sys.exit(f"Instrument rejected '{cmd}' (*ESR? = {esr}).")

        ok = inst.query(f"LDPAT? {ref}")     # pre-check, IQproducer expects ENABLE
        if ok.strip().upper() != "ENABLE":
            sys.exit(f"Instrument says pattern cannot be loaded into {mem}: {ok}")
        checked(f"LDPAT {ref}")
        inst.query("ESR2?")                  # IQproducer also reads ESR2/ESR3 once
        inst.query("ESR3?")
        t0 = time.time()
        print("  polling ESR2? ", end="", flush=True)
        while True:                          # ESR2 value 16 = load finished
            time.sleep(1)
            ans = inst.query("ESR2?", quiet=True)
            try:
                v = int(float(ans))
            except ValueError:
                v = 0
            print("." if not v & 16 else f" {ans}", end="", flush=True)
            if v & 16:
                print()
                break
            if time.time() - t0 > args.load_timeout:
                print(f" last answer {ans!r}")
                sys.exit("Timed out waiting for LDPAT to finish.")
        print(f"Loaded into {mem} in {time.time() - t0:.0f} s")
        checked(f'PAT {ref}')                # select for output
        sel = inst.query(f"PAT? {mem}")      # -> "package","name"
        if sel.replace(" ", "") != f'"{args.package}","{args.name}"':
            sys.exit(f"Selection check failed: {mem} reports {sel}")
        print(f"Verified: {mem} plays {sel}")

        if not args.no_rf_setup:             # commands per MG3700A operation manual ch. 4
            print("RF setup:")
            if mem in ("WMA", "WMB"):
                if inst.query("PATADD?").split()[-1].upper() == "ADD":
                    checked(f"PATWMOUT {mem}")   # only this memory to the modulator
                else:
                    print("  (Defined mode: memory routing left as it is)")
            checked("DMOD ON")
            checked(f"FREQ {round(args.freq * 1e6)}HZ")   # whole Hz, as the manual allows
            checked(f"OLVL {args.level:.2f}DBM")
            if args.rf != "keep":
                checked(f"LVL {args.rf.upper()}")
            state = {q: inst.query(q + "?", quiet=True).split(None, 1)[-1]
                     for q in ("FREQ", "OLVL", "PATWMOUT", "DMOD", "LVL")}
            print("  now: " + ", ".join(f"{k} {v}" for k, v in state.items()))
            if state["LVL"].upper() != "ON":
                print("  RF output is OFF - switch it on at the instrument or use --rf on.")

        for c in args.cmd:                   # extra raw commands
            if c.rstrip().endswith("?"):
                inst.query(c)
            else:
                checked(c)
        inst.query("*OPC?")
    finally:
        inst.close()


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_argument_group("scenario")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {__version__} ({__date__})")
    g.add_argument("--pos", default="51.62694,3.70028,50",
                   help="lat,lon,height for gps-sdr-sim -l; height is above the WGS84 "
                        "ellipsoid (receivers show about 45 m less as MSL in Zeeland). "
                        "Default %(default)s = Neeltje Jans, Oosterscheldekering")
    g.add_argument("--rate", type=float, default=2.6e6,
                   help="sample rate in Hz (default %(default).0f)")
    g.add_argument("--duration", type=int, default=0,
                   help="seconds; default = as long as ARB memory allows")
    g.add_argument("-t", help="start time YYYY/MM/DD,hh:mm:ss (within ephemeris day)")
    g.add_argument("-T", help="like -t but re-dates the ephemeris; 'now' allowed")
    g.add_argument("--no-iono", action="store_true", help="gps-sdr-sim -i")
    g.add_argument("--gpssim-extra", nargs=argparse.REMAINDER, default=[],
                   help="anything after this goes straight to gps-sdr-sim (last option)")
    g = ap.add_argument_group("files and tools")
    g.add_argument("--workdir", default=".", help="working directory (default .)")
    g.add_argument("--eph", help="ephemeris file (RINEX 2 or 3, .gz ok)")
    g.add_argument("--upload", metavar="FILE.wvi",
                   help="upload + load an existing (e.g. Convert-signed) .wvi and its "
                        ".wvd; package and name are read from the .wvi")
    g.add_argument("--bin", help="existing gps-sdr-sim output (-b 16) to use; "
                                 "skips steps 1-3. Give the matching --rate!")
    g.add_argument("--gpssim", default="gps-sdr-sim", help="path to gps-sdr-sim")
    g.add_argument("--package", default="GPS", help="MG3700A package, max 30 chars")
    g.add_argument("--name", default="GPS_L1", help="pattern name, max 20 chars")
    g.add_argument("--long", action="store_true",
                   help="allow patterns up to memory A+B combined (LONG); "
                        "default limit is one memory, ~103 s at 2.6 Msps. "
                        "Loading a LONG pattern clears ALL patterns from A and B.")
    g.add_argument("--std-memory", action="store_true",
                   help="instrument without the memory option (256 Msamples)")
    g.add_argument("--keep", action="store_true",
                   help="keep the gps-sdr-sim .bin intermediate")
    g = ap.add_argument_group("instrument")
    g.add_argument("--host", default="192.168.3.116",
                   help="MG3700A address (default %(default)s = anritsu-mg3700a.wbnet)")
    g.add_argument("--makewv", metavar="PATH",
                   help="Anritsu MakeWvFile.exe (from app note MG3700A-E-F-11); default: "
                        "MakeWvFile.exe next to this script, else on PATH")
    g.add_argument("--csv", action="store_true",
                   help="write <name>.csv for IQproducer Convert instead of .wvi/.wvd, then stop")
    g.add_argument("--no-transfer", action="store_true",
                   help="stop after writing .wvi/.wvd; no FTP, no load")
    g.add_argument("--ftp-user", default="MG3700",
                   help="FTP user (default %(default)s, as in IQproducer)")
    g.add_argument("--ftp-pass", default=None,
                   help="FTP password; default: env MG3700A_FTP_PASS, else the "
                        "factory default 'password' (seen in IQproducer traffic)")
    g.add_argument("--ftp-port", type=int, default=21)
    g.add_argument("--load", action="store_true",
                   help="after FTP, load the pattern into memory A and select it")
    g.add_argument("--port", type=int, default=49153, help="remote port (default 49153)")
    g.add_argument("--load-timeout", type=int, default=600)
    g.add_argument("--freq", type=float, default=1575.42,
                   help="RF frequency in MHz set after loading (default %(default)s, GPS L1)")
    g.add_argument("--level", type=float, default=-110.0,
                   help="RF output level in dBm, composite of all satellites "
                        "(default %(default)s; range -140 to +13)")
    g.add_argument("--rf", choices=("keep", "on", "off"), default="keep",
                   help="RF output after loading: keep as is (default), on or off")
    g.add_argument("--no-rf-setup", action="store_true",
                   help="only load and select; leave routing, modulation, frequency and level alone")
    g.add_argument("--cmd", action="append", default=[],
                   help="extra remote command after loading (repeatable)")
    args = ap.parse_args()
    if not -140 <= args.level <= 13:
        sys.exit("--level must be -140 to +13 dBm.")
    if not 0.25 <= args.freq <= 6000:
        sys.exit("--freq must be 0.25 to 6000 MHz (3000 without the 6 GHz option).")
    print(f"gps2mg3700.py {__version__} ({__date__})")

    for val, mx, what in ((args.package, 30, "package"), (args.name, 20, "name")):
        if not val or len(val) > mx or re.search(r'[\\/:*?"<>| ]', val):
            sys.exit(f"Bad {what} {val!r} (max {mx} chars, no spaces or \\/:*?\"<>|)")
    if not 20e3 <= args.rate <= 160e6:
        sys.exit("Rate must be 20 kHz .. 160 MHz.")
    maxdur = int(mem_limit(args) / args.rate)
    if args.duration <= 0:
        args.duration = maxdur
    elif args.duration > maxdur:
        sys.exit(f"--duration {args.duration} s exceeds ARB memory ({maxdur} s max).")
    if not args.no_transfer and args.ftp_pass is None:
        args.ftp_pass = os.environ.get("MG3700A_FTP_PASS")
        if args.ftp_pass is None:
            args.ftp_pass = "password"     # VxWorks FTP factory default
    if args.load and args.no_transfer:
        sys.exit("--load and --no-transfer exclude each other.")
    if not (args.csv or args.upload) and not find_makewv(args):
        sys.exit("No MakeWvFile.exe found. Put it (with MG37WP06.dll) next to this script, "
                 "give --makewv PATH, or use --csv and IQproducer Convert.")
    for attr in (() if (args.bin or args.upload) else ("gpssim",)):
        exe = shutil.which(getattr(args, attr))
        if not exe:
            sys.exit(f"Cannot find --{attr} program {getattr(args, attr)!r}.")
        setattr(args, attr, os.path.abspath(exe))
    os.makedirs(args.workdir, exist_ok=True)
    outdir = os.path.join(args.workdir, args.name)
    os.makedirs(outdir, exist_ok=True)

    if args.upload:
        wvi = args.upload
        wvd = os.path.splitext(wvi)[0] + ".wvd"
        if not (os.path.isfile(wvi) and os.path.isfile(wvd)):
            sys.exit(f"Need both {wvi} and {wvd}.")
        hdr = dict(l.split(" = ", 1) for l in open(wvi, encoding="ascii",
                   errors="replace").read().splitlines() if " = " in l)
        args.package, args.name = hdr.get("Package"), hdr.get("Pattern Name")
        if not args.package or not args.name:
            sys.exit(f"{wvi}: no Package / Pattern Name line.")
        if os.path.splitext(os.path.basename(wvi))[0] != args.name:
            sys.exit(f"File name must equal the Pattern Name in the header ({args.name}).")
        print(f"Uploading {args.package}/{args.name} "
              f"({hdr.get('Data Points', '?')} samples at {hdr.get('Sampling Rate', '?')}, "
              f"RMS {hdr.get('RMS Value', '?')})")
        if args.no_transfer:
            sys.exit("--upload with --no-transfer does nothing.")
        step("6/7 FTP transfer")
        ftp_upload(args, [wvi, wvd])
        if args.load:
            step("7/7 Load into ARB memory")
            load_pattern(args, os.path.getsize(wvd))
        print(f"\nDone: {args.package}/{args.name} uploaded"
              + (" and selected." if args.load else "."))
        return
    if args.bin:
        step("1-3/7 Using existing gps-sdr-sim output")
        binpath = args.bin
        if not os.path.isfile(binpath):
            sys.exit(f"--bin file not found: {binpath}")
        print(f"{binpath}: interpreted at {args.rate / 1e6:g} Msps, 16-bit I/Q")
    else:
        step("1/7 Ephemeris")
        eph = find_or_get_ephemeris(args)
        step("2/7 RINEX check / conversion")
        eph = ensure_rinex2(eph, args.workdir)
        print(f"Using {eph}")

        step(f"3/7 gps-sdr-sim ({args.duration} s at {args.rate / 1e6:g} Msps)")
        binpath = os.path.join(outdir, "gpssim.bin")
        run_gpssim(args, eph, binpath)

    if args.csv:
        step("4/7 Writing CSV for IQproducer Convert")
        write_csv(binpath, outdir, args)
        if not args.keep and not args.bin:
            os.remove(binpath)
        return
    makewv = find_makewv(args)
    if makewv:
        step("4-5/7 Scaling + MakeWvFile (signed pattern)")
        wvi, wvd = make_signed(binpath, outdir, args, makewv)
    else:
        sys.exit("No MakeWvFile.exe found. Put it next to this script, give --makewv PATH, "
                 "or use --csv and IQproducer Convert.")
    if not args.keep and not args.bin:      # never delete a file the user supplied
        os.remove(binpath)


    if args.no_transfer:
        print(f"\nDone. Copy {args.name}.wvi/.wvd to the MG3700A package "
              f"'{args.package}' (or rerun without --no-transfer).")
        return
    step("6/7 FTP transfer")
    ftp_upload(args, [wvi, wvd])

    if args.load:
        step("7/7 Load into ARB memory")
        load_pattern(args, os.path.getsize(wvd))
    print(f"\nDone: pattern {args.package}/{args.name} is on the MG3700A"
          + (" and selected." if args.load else "."))


if __name__ == "__main__":
    main()
