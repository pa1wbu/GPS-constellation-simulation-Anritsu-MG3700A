#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
# Copyright (c) 2026, Wilko Bulte, PA1WBU
r"""
mg3700clean.py - list and clean up waveform patterns on an Anritsu MG3700A
Version 1.2.3, 2026-11-25 (1.2.3: ignores VxWorks '', '.', '..' entries; 1.2.2: shows non-pattern files; 1.2.1: PATNAME? index from 0; 1.2: empty package folders; 1.1: memory check)

  python mg3700clean.py list
      memories A and B (loaded patterns, free space) and every package and
      pattern on the hard disk (/hdd0/PACKAGE)

  python mg3700clean.py unload WMB GPS100/GPS100 [more ...]
      remove patterns from ARB memory (DELFILEWM); the hard-disk copy stays
  python mg3700clean.py unload ALL
      clear both memories A and B

  python mg3700clean.py delete GPSSIM/LDTEST GPS_TEST/GPSTEST [more ...]
      delete patterns from the hard disk (DELFILEHDD); asks for 'yes' first;
      a package folder left empty is removed too (re-created on upload)

  python mg3700clean.py prune
      remove package folders that hold no files at all; asks for 'yes' first

Patterns are named PACKAGE/PATTERN, exactly as 'list' shows them; no wildcards.
Commands per the MG3700A operation manual, chapter 4 (DELFILEWM, DELFILEHDD,
PATNUM?, PATNAME?, WMSPC?). FTP login and port as in gps2mg3700.py.
"""
__version__ = "1.2.3"
__date__ = "2026-11-25"

import argparse
import ftplib
import os
import socket
import sys
import time


class Inst:
    def __init__(self, host, port):
        self.s = socket.create_connection((host, port), timeout=10)
        self.buf = b""

    def write(self, cmd):
        self.s.sendall(cmd.encode() + b"\r\n")
        time.sleep(0.010)

    def query(self, cmd):
        self.write(cmd)
        while b"\n" not in self.buf:
            try:
                chunk = self.s.recv(4096)
            except socket.timeout:
                raise RuntimeError(f"no answer to '{cmd}' within 10 s "
                                   "(check the instrument's screen for an error message)")
            if not chunk:
                raise ConnectionError("instrument closed the connection")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode(errors="replace").strip()

    def checked(self, cmd):
        self.write("*CLS")
        self.write(cmd)
        esr = int(float(self.query("*ESR?").split()[-1]))
        if esr & 0x3C:
            raise RuntimeError(f"instrument rejected '{cmd}' (*ESR? = {esr})")


SPECIAL = {"", ".", ".."}            # VxWorks NLST lists these in every folder


def ftp_names(ftp):
    """NLST of the current folder without '', '.' and '..'."""
    try:
        raw = ftp.nlst()
    except ftplib.error_perm:          # some servers answer an empty folder with 550
        return []
    return [n for n in (os.path.basename(x.rstrip("/")) for x in raw) if n not in SPECIAL]


def mib(n):
    return f"{int(n) / 2**20:7.1f} MiB"


def memory_contents(inst):
    out = {}
    for m in ("WMA", "WMB"):
        free, _, total = inst.query(f"WMSPC? {m}").split()[-1].split(",")[:3]
        ans = inst.query(f"PATNUM? {m}")
        try:
            n = int(float(ans.split()[-1]))
        except (ValueError, IndexError):
            print(f"  (unexpected answer to PATNUM? {m}: {ans!r}; treating as empty)")
            n = 0
        names = []
        for i in range(n):                            # index starts at 0 (manual: LOADEDFILENAME?)
            ans = inst.query(f"PATNAME? {m},{i}")
            if ans.upper().startswith("PATNAME"):     # in case headers are on
                ans = ans.split(" ", 1)[-1]
            names.append(ans.replace('"', "").replace(", ", ","))
        out[m] = (int(free), int(total), [x for x in names if x and x != ","])
    return out


def hdd_contents(ftp):
    ftp.cwd("/hdd0/PACKAGE")
    result = {}
    for pkg in sorted(ftp_names(ftp)):
        try:
            ftp.cwd(f"/hdd0/PACKAGE/{pkg}")
        except ftplib.error_perm:
            continue                                  # a file, not a package
        files = ftp_names(ftp)
        pats = {}
        other = []
        for f in files:
            stem, ext = os.path.splitext(f)
            if ext.lower() == ".wvd":
                try:
                    pats[stem] = ftp.size(f)
                except ftplib.all_errors:
                    pats[stem] = None
            elif ext.lower() == ".wvi":
                pats.setdefault(stem, None)
            else:
                other.append(f)
        result[pkg] = (pats, other)
        ftp.cwd("/hdd0/PACKAGE")
    return result


def folder_files(ftp, pkg):
    """Names in /hdd0/PACKAGE/<pkg>, or None if it is not a folder."""
    if pkg in SPECIAL or "/" in pkg:
        return None
    try:
        ftp.cwd(f"/hdd0/PACKAGE/{pkg}")
    except ftplib.error_perm:
        return None
    files = ftp_names(ftp)
    ftp.cwd("/hdd0/PACKAGE")
    return files


def remove_if_empty(ftp, pkg):
    """Remove the package folder only when it holds no files at all."""
    if pkg in SPECIAL or "/" in pkg:   # never '', '.', '..' or a path
        return False
    files = folder_files(ftp, pkg)
    if files is None or files:
        return False
    ftp.cwd("/hdd0/PACKAGE")
    try:
        ftp.rmd(pkg)
    except ftplib.error_perm as e:
        print(f"  could not remove empty package folder {pkg}: {e}")
        return False
    print(f"Removed empty package folder {pkg}")
    return True


def parse_refs(items):
    refs = []
    for it in items:
        if it.count("/") != 1 or not all(it.split("/")):
            sys.exit(f"'{it}' is not PACKAGE/PATTERN")
        refs.append(tuple(it.split("/")))
    return refs


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__} ({__date__})")
    ap.add_argument("action", choices=("list", "unload", "delete", "prune"))
    ap.add_argument("items", nargs="*", help="WMA|WMB|ALL then PACKAGE/PATTERN ... (unload); "
                                             "PACKAGE/PATTERN ... (delete)")
    ap.add_argument("--host", default="192.168.3.116")
    ap.add_argument("--port", type=int, default=49153)
    ap.add_argument("--ftp-user", default="MG3700")
    ap.add_argument("--ftp-pass", default=os.environ.get("MG3700A_FTP_PASS", "password"))
    ap.add_argument("--ftp-port", type=int, default=21)
    args = ap.parse_args()

    inst = Inst(args.host, args.port)
    idn = inst.query("*IDN?")
    if "MG3700A" not in idn.upper():
        sys.exit(f"{args.host} is not an MG3700A ({idn!r})")

    if args.action == "list":
        mem = memory_contents(inst)
        for m, (free, total, names) in mem.items():
            print(f"Memory {m[-1]}: {mib(free)} free of {mib(total)}")
            for nm in names:
                print(f"    {nm.replace(',', '/')}")
        ftp = ftplib.FTP(timeout=60)
        ftp.connect(args.host, args.ftp_port)
        ftp.login(args.ftp_user, args.ftp_pass)
        print("Hard disk /hdd0/PACKAGE:")
        for pkg, (pats, other) in hdd_contents(ftp).items():
            print(f"  {pkg}/")
            if other:
                print(f"    (other files: {', '.join(repr(o) for o in other)})")
            for p, size in sorted(pats.items()):
                print(f"    {pkg + '/' + p:<40} {mib(size) if size is not None else '      ? MiB'}")
        ftp.quit()

    elif args.action == "unload":
        if not args.items:
            sys.exit("unload needs WMA, WMB or ALL, then PACKAGE/PATTERN ...")
        mem = args.items[0].upper()
        loaded = memory_contents(inst)
        if mem == "ALL":
            if len(args.items) > 1:
                sys.exit("unload ALL takes no pattern names")
            if not loaded["WMA"][2] and not loaded["WMB"][2]:
                print("Memories A and B are already empty; nothing to do.")
            else:
                inst.checked("DELFILEWM ALL")
                print("Memories A and B cleared (hard-disk files untouched).")
        elif mem in ("WMA", "WMB", "LONG"):
            refs = parse_refs(args.items[1:])
            if not refs:
                sys.exit("name at least one PACKAGE/PATTERN")
            present = set(loaded["WMA"][2] + loaded["WMB"][2]) if mem == "LONG" \
                else set(loaded[mem][2])
            for pkg, pat in refs:
                if f"{pkg},{pat}" not in present:
                    print(f"Skipped {pkg}/{pat}: not loaded in {mem}"
                          + ("" if present else f" ({mem} is empty)"))
                    continue
                inst.checked(f'DELFILEWM {mem},"{pkg}","{pat}"')
                print(f"Unloaded {pkg}/{pat} from {mem}")
        else:
            sys.exit("first item must be WMA, WMB, LONG or ALL")
        for m in ("WMA", "WMB"):
            print(f"{m}: {mib(inst.query(f'WMSPC? {m}').split()[-1].split(',')[0])} free")

    elif args.action == "delete":  # delete from hard disk
        refs = parse_refs(args.items)
        if not refs:
            sys.exit("name at least one PACKAGE/PATTERN to delete")
        ftp = ftplib.FTP(timeout=60)
        ftp.connect(args.host, args.ftp_port)
        ftp.login(args.ftp_user, args.ftp_pass)
        hdd = {k: v[0] for k, v in hdd_contents(ftp).items()}
        ftp.quit()
        missing = [f"{p}/{n}" for p, n in refs if n not in hdd.get(p, {})]
        if missing:
            sys.exit("Not on the hard disk (nothing deleted): " + ", ".join(missing))
        print("To be deleted from the MG3700A hard disk - this cannot be undone:")
        for p, n in refs:
            size = hdd[p][n]
            print(f"    {p + '/' + n:<40} {mib(size) if size is not None else ''}")
        if input(f"Type yes to delete these {len(refs)} pattern(s): ").strip() != "yes":
            sys.exit("Nothing deleted.")
        for p, n in refs:
            inst.checked(f'DELFILEHDD "{p}","{n}"')
            print(f"Deleted {p}/{n}")
        ftp = ftplib.FTP(timeout=60)
        ftp.connect(args.host, args.ftp_port)
        ftp.login(args.ftp_user, args.ftp_pass)
        for p in sorted({p for p, _ in refs}):   # recreated on the next upload anyway
            remove_if_empty(ftp, p)
        ftp.quit()
        print("Patterns still loaded in memory stay there until unloaded or power-off.")

    elif args.action == "prune":
        ftp = ftplib.FTP(timeout=60)
        ftp.connect(args.host, args.ftp_port)
        ftp.login(args.ftp_user, args.ftp_pass)
        ftp.cwd("/hdd0/PACKAGE")
        empty = []
        for pkg in sorted(ftp_names(ftp)):
            files = folder_files(ftp, pkg)
            if files == []:
                empty.append(pkg)
            elif files and not any(f.lower().endswith((".wvi", ".wvd")) for f in files):
                print(f"{pkg}: no patterns, but holds {', '.join(repr(f) for f in files)}"
                      " - left alone")
        if not empty:
            print("No empty package folders.")
        else:
            print("Empty package folders: " + ", ".join(empty))
            if input(f"Type yes to remove these {len(empty)} folder(s): ").strip() != "yes":
                sys.exit("Nothing removed.")
            for pkg in empty:
                remove_if_empty(ftp, pkg)
        ftp.quit()


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:          # instrument rejected a command
        sys.exit(f"Stopped: {e}")
    except ftplib.all_errors as e:     # includes OSError (network, refused, timeout)
        sys.exit(f"Stopped: cannot talk to the MG3700A ({e})")
