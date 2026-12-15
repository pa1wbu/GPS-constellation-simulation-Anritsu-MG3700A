# Third-party notices

## gps-sdr-sim

This project depends on, and redistributes, **gps-sdr-sim** — the GPS L1 C/A
baseband signal generator that produces the I/Q samples which the scripts here
turn into an MG3700A waveform pattern. Without it this project would not exist.

- Author: Takuji Ebinuma (osqzss)
- Upstream: https://github.com/osqzss/gps-sdr-sim
- Version used: commit 28ca29a (2025-01-07), source unmodified
- Licence: MIT, Copyright (c) 2015-2025 Takuji Ebinuma
- Included here:
  - `gps-sdr-sim-win64/src/` — the unmodified upstream source
    (`gpssim.c`, `gpssim.h`, `getopt.c`, `getopt.h`) with its `LICENSE`
  - `bin/gps-sdr-sim.exe` — a Windows x64 build of that source; how it was
    built is in `gps-sdr-sim-win64/BUILD.md`

The full MIT licence text is reproduced in `gps-sdr-sim-win64/src/LICENSE` and
applies to those files and to the binary, irrespective of the BSD 2-Clause
licence of the rest of this repository.

The small Windows build shims in `gps-sdr-sim-win64/` (`inc/`, `winstub.c`,
`msvcrt.def`) were written for this repository and fall under its BSD 2-Clause
licence.

## Data

- Broadcast ephemeris: International GNSS Service (IGS), obtained from the
  BKG GNSS Data Center (https://igs.bkg.bund.de/). `examples/brdc3270.26n` is
  derived from such a file.

## Not included

Anritsu MG3700A, IQproducer, MakeWvFile and MG37WP06.dll are Anritsu products
and trademarks. Their software is not part of this repository and must be
obtained from Anritsu: MakeWvFile.exe and MG37WP06.dll are attached to
application note MG3700A-E-F-11. The application note and IQproducer are
available from the Anritsu website; registering there is recommended for access
to all the relevant documentation and tools.
