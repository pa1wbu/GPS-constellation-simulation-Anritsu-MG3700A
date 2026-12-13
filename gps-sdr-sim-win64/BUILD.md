# gps-sdr-sim Windows x64 build

```text
gps-sdr-sim.exe - Windows x64 build of https://github.com/osqzss/gps-sdr-sim
Package gps-sdr-sim-win64, build 1, built 2026-11-24 (notes updated 2026-11-25)
commit 28ca29a (2025-01-07), source unmodified (in src/, MIT licence, Copyright (c) 2015-2025 Takuji Ebinuma).
SHA-256 59db4f9fa5e515a2a2950ba4c00a02a1998ad6521f45d637f70da25b34a7c096

Cross-built with clang 18 + lld-link against msvcrt.dll, using the minimal
headers in inc/ and the startup stub winstub.c:
  CF="--target=x86_64-pc-windows-msvc -O2 -nostdinc -isystem $(clang -print-resource-dir)/include
      -isystem inc -fno-builtin-round -mno-stack-arg-probe"
  clang $CF -c src/gpssim.c; clang $CF -Isrc -c src/getopt.c; clang $CF -c winstub.c
  llvm-dlltool -m i386:x86-64 -d msvcrt.def -l msvcrt.lib
  lld-link /out:gps-sdr-sim.exe /subsystem:console /entry:mainCRTStartup /nodefaultlib
           /stack:16777216,16777216 gpssim.obj getopt.obj winstub.obj msvcrt.lib

Quick test (from the repository root):
  bin\gps-sdr-sim.exe -e examples\brdc3270.26n -l 51.98,5.91,30 -t 2026/11/23,12:00:00 -s 2600000 -b 16 -d 5 -o t.bin
  -> 14 satellites listed, t.bin = 50,960,000 bytes

Verified on Windows (2026-11-24): the test output t.bin is bit-identical to a native
Linux build of the same source (SHA-256 01342FAF10CCC719D77E299FFE56C23DF089E70E78B1FC73B3F07A2C41AA3771).
```
