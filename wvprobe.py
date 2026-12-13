#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
# Copyright (c) 2026, Wilko Bulte, PA1WBU
"""
wvprobe.py - find out which .wvi changes the MG3700A accepts.
Version 2.0, 2026-11-25 (2.0: tests in the Convert_IQproducer folder; never overwrites)

Takes a genuine IQproducer Convert pair (e.g. WVTEST_IQ.wvi/.wvd), uploads a
set of variants by FTP and asks the instrument  LDPAT? WMA,"pkg","name"  for
each - ENABLE means it would load. Nothing is loaded into ARB memory.
The uploaded test files are deleted again afterwards (use --keep to keep them).

  python wvprobe.py WVTEST_IQ.wvi WVTEST_IQ.wvd [--host 192.168.3.116]
"""
__version__ = "2.0"
__date__ = "2026-11-25"

import argparse
import ftplib
import io
import os
import socket
import time

ap = argparse.ArgumentParser()
ap.add_argument("--version", action="version", version=f"%(prog)s {__version__} ({__date__})")
ap.add_argument("wvi")
ap.add_argument("wvd")
ap.add_argument("--host", default="192.168.3.116")
ap.add_argument("--keep", action="store_true")
args = ap.parse_args()

orig_wvi = open(args.wvi, "rb").read().decode("ascii")
wvd = open(args.wvd, "rb").read()
orig_name = [l for l in orig_wvi.split("\r\n") if l.startswith("Pattern Name = ")][0][15:]


def edit(text, **fields):
    out = []
    for line in text.split("\r\n"):
        key = line.split(" = ")[0]
        k2 = key.replace(" ", "_")
        if k2 in fields:
            line = f"{key} = {fields[k2]}"
        out.append(line)
    return "\r\n".join(out)


# All variants go into the Convert_IQproducer folder, which matches the
# Package line (test B of the first run). Names are unique test names.
PKG = "Convert_IQproducer"
tests = [
    ("C pattern name changed (file + header)", PKG, "PRB_NAME",
     edit(orig_wvi, Pattern_Name="PRB_NAME")),
    ("D file renamed, header name unchanged", PKG, "PRB_FILE", orig_wvi),
    ("E name + RMS Value changed", PKG, "PRB_RMS",
     edit(orig_wvi, Pattern_Name="PRB_RMS", RMS_Value="1500")),
    ("F name + Sampling Rate changed", PKG, "PRB_RATE",
     edit(orig_wvi, Pattern_Name="PRB_RATE", Sampling_Rate="2600000Hz", Bandwidth="2600000Hz")),
    ("G name + Data Points/Frame Length changed", PKG, "PRB_LEN",
     edit(orig_wvi, Pattern_Name="PRB_LEN", Data_Points="500", Frame_Length="500")),
    ("H Package line changed, own folder", "WVPROBE", "PRB_PKG",
     edit(orig_wvi, Pattern_Name="PRB_PKG", Package="WVPROBE")),
]
sock = socket.create_connection((args.host, 49153), timeout=10)
buf = b""


def query(cmd):
    global buf
    sock.sendall(cmd.encode() + b"\r\n")
    time.sleep(0.01)
    while b"\n" not in buf:
        buf += sock.recv(4096)
    line, buf = buf.split(b"\n", 1)
    return line.decode(errors="replace").strip()


print("Instrument:", query("*IDN?"))
ftp = ftplib.FTP(timeout=60); ftp.connect(args.host, int(os.environ.get("FTPPORT", 21)))
ftp.login("MG3700", "password")
uploaded = []
for desc, pkg, name, text in tests:
    ftp.cwd("/hdd0/PACKAGE")
    try:
        ftp.cwd(pkg)
    except ftplib.error_perm:
        ftp.mkd(pkg)
        ftp.cwd(pkg)
    try:
        existing = [os.path.basename(x) for x in ftp.nlst()]
    except ftplib.error_perm:            # some servers answer an empty dir with 550
        existing = []
    if f"{name}.wvi" in existing or f"{name}.wvd" in existing:
        print(f"{desc:45s} -> SKIPPED: {pkg}/{name} already exists, not touching it")
        continue
    ftp.storbinary(f"STOR {name}.wvi", io.BytesIO(text.encode("ascii")))
    ftp.storbinary(f"STOR {name}.wvd", io.BytesIO(wvd[:2000] if name == "PRB_LEN" else wvd))
    uploaded.append((pkg, name))
    ans = query(f'LDPAT? WMA,"{pkg}","{name}"')
    print(f"{desc:45s} -> {ans}")

if not args.keep:
    for pkg, name in uploaded:
        ftp.cwd(f"/hdd0/PACKAGE/{pkg}")
        for ext in ("wvi", "wvd"):
            try:
                ftp.delete(f"{name}.{ext}")
            except ftplib.error_perm as e:
                print(f"could not delete {pkg}/{name}.{ext}: {e}")
    print("Removed only the PRB_* test files this run uploaded.")
ftp.quit()
sock.close()
