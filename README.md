# GPS constellation simulation on the Anritsu MG3700A

Turn an Anritsu MG3700A vector signal generator into a GPS L1 C/A constellation
simulator. A real broadcast ephemeris goes in, a signed ARB waveform pattern
comes out, and the generator plays a sky full of satellites at a position and
time of your choice. One command does everything from ephemeris download to a
selected pattern at 1575.42 MHz.

Verified on an MG3700A with firmware 2.09, the 512 Msample (2 × 1 GiB) memory
option and IQproducer 18.00, driven from Windows. Two receivers, a u-blox and a
GPS-only puck, got fixes at the simulated position within a few metres.

```
ephemeris (BKG, RINEX 3) -> RINEX 2 -> gps-sdr-sim -> scale to RMS 1500
  -> Anritsu MakeWvFile (signs the pattern) -> FTP to the MG3700A hard disk
  -> load into ARB memory -> route that memory, 1575.42 MHz, -110 dBm
```

## What a looped ARB pattern can and cannot do

**What it can do.** It plays a realistic GPS L1 C/A sky, generated from a real
broadcast ephemeris, at a position and time you choose. Within one loop a
receiver can acquire, track and make a cold-start fix (it needs 18–36 s of
clean navigation data). That makes it good for:

- acquisition and time-to-first-fix (TTFF) tests
- sensitivity tests, by stepping the level down
- interference and blocking tests, with a second source added
- checking that a receiver works at all, with a recognisable fake position

**What it cannot do.** The pattern plays from ARB memory and loops: up to about
103 s per memory at 2.6 Msps, or about 206 s using both memories. (The
MG3700A has two ARB memory banks, A and B, each of 2²⁸ samples with the
memory option. A pattern normally sits in one bank; with `--long` one pattern
spans both banks, A+B.) At every loop
restart the GPS time jumps back and the receiver loses lock or briefly jumps
position. So it is not suited to long timing or holdover runs, or to anything
that needs a continuous, ever-advancing GPS time.

### Longer patterns at a lower sample rate

The playing time depends only on the number of samples, not on the number of
satellites: each sample is one I/Q pair (4 bytes in ARB memory) holding the sum
of all satellites. One memory bank (A or B) holds 2²⁸ samples, so the time is 2²⁸ divided by
the sample rate.

The default 2.6 Msps passes ±1.3 MHz of complex baseband, the whole C/A main
lobe (±1.023 MHz). With I/Q sampling the rate only has to equal the bandwidth,
not twice it, so a lower rate still works; it just trims the edges of the main
lobe. For example 1.5 × the chip rate:

```powershell
python gps2mg3700.py -T now --rate 1534500 --duration 170 --gpssim .\bin\gps-sdr-sim.exe --name GPS170 --load
```

| Rate | Bandwidth kept | One bank (A or B) | Both banks, A+B (`--long`) |
| --- | --- | --- | --- |
| 2.6 Msps (default) | ±1.3 MHz, full main lobe | about 103 s | about 206 s |
| 1.5345 Msps | ±0.77 MHz, main lobe trimmed | about 174 s | about 348 s |

The trimmed spectrum costs an estimated 1 dB or less of C/N0 and a slightly
rounded correlation peak; for acquisition, tracking and a fix that should be
harmless. gps-sdr-sim accepts rates from 1 Msps. Tested on the MG3700A with
the 170 s example above (December 2026): a 3D fix with 11 satellites tracked,
HDOP 0.8, within about 8 m of the simulated position. It matches the playing times of Anritsu's own
GPS tool (see [Anritsu's own GPS tool](#anritsus-own-gps-tool)).

## Caveats: read this before you connect a receiver

A GPS simulator lies to a receiver very convincingly, and receivers remember
what they were told. Treat every device you connect as one you may have to
reset afterwards.

- **Only connect receivers you can reset.** You need a way to clear stored
  time, position, almanac and ephemeris: a cold start or factory reset command
  (u-blox: UBX-CFG-RST in u-center), or removing the backup battery. Many
  receivers keep this data in battery-backed RAM or flash, so a power cycle is
  not enough. If you cannot reset a device (a sealed tracker, a car's
  navigation unit, a phone you rely on), do not expose it to the simulator.
- **Never connect a production GPSDO or timing reference.** That includes the
  GPSDO disciplining your shack's 10 MHz, an NTP or PTP time server, a station
  clock, or anything a repeater, network or other equipment depends on. It
  will accept the simulated time, and at every loop restart that time jumps
  back. It may step its clock, discipline its oscillator to nonsense, or keep a
  wrong date after it is back on the real sky.
- **Be careful with dates.** A simulated date in the future (`-T` with a
  future time) can push a receiver's stored time forward. Some receivers then
  misread the GPS week rollover and end up years off, which may survive a
  restart. Prefer `-T now` or a past date.
- **Mind devices that act on their position.** Drones (home point,
  geofencing, no-fly zones), trackers and loggers (false tracks in a history
  you or others rely on), and anything that sets its time zone or clock from
  GPS. Disconnect, or disable that behaviour, before testing.
- **Keep it in the cable or the box.** Transmitting on GPS L1 is not allowed.
  Even a weak leak can disturb GPS
  receivers nearby. Use cabled connections or a shielded box, keep levels
  realistic (see [Signal levels](#signal-levels)), and switch the RF output off
  at the end of a session.
- **Reset after every session.** Cold-start or reset every receiver that saw
  the simulator before it goes back into real use, and check that it shows
  the right time and position on the real sky.

## What you need

| Item | Notes |
| --- | --- |
| Anritsu MG3700A | On the LAN; tested with firmware 2.09 and the ARB memory option |
| Windows PC | Python 3.10 or newer, with numpy and truststore (`pip install numpy truststore`) |
| `gps-sdr-sim.exe` | Included in `bin/`: an unmodified build of [osqzss/gps-sdr-sim](https://github.com/osqzss/gps-sdr-sim), see `gps-sdr-sim-win64/BUILD.md` |
| `MakeWvFile.exe` + `MG37WP06.dll` | **Not included** (Anritsu software). They ship as a file attachment on page 49 of Anritsu application note MG3700A-E-F-11 (MATLAB programmed samples; the attachment `MATLAB_ProgrammedSamples2008.zzz` is a zip). The application note can be downloaded from the Anritsu support website (registration required, see below). Put **both** next to `gps2mg3700.py`. |
| Optional: IQproducer | Its Convert tool is the fallback if you don't have MakeWvFile. Also downloaded from the Anritsu support website |
| Anritsu account | Register on the Anritsu support website; you need it to download both the application note (MakeWvFile) and IQproducer |
| Bench | DC block, attenuators, good coax, or a radiating test antenna; a metal box for the receiver |

The MG3700A only accepts patterns that carry an Anritsu licence signature in
the `.wvi` header. That's why an Anritsu tool (MakeWvFile or Convert) must
write every pattern; self-written headers are refused with `NEED_LICENSE`.

## Quick start

```powershell
pip install numpy truststore
python gps2mg3700.py -T now --duration 100 --gpssim .\bin\gps-sdr-sim.exe --name GPS100 --load --rf on
```

This downloads yesterday's broadcast ephemeris from BKG Frankfurt (anonymous,
converted from RINEX 3 to 2), simulates 100 s at the default position (Neeltje
Jans, Oosterscheldekering; change with `--pos lat,lon,height`), has MakeWvFile
sign it, uploads it, loads it into whichever ARB memory has room, verifies the
selection, routes only that memory to the modulator, and sets 1575.42 MHz at
−110 dBm with the RF output on.

truststore makes Python verify the BKG download's HTTPS certificate against the
Windows certificate store, as your browser does, which avoids certificate
errors on many PCs. If the download still fails, fetch the file in a browser
and pass it with `--eph`.

A 100 s pattern takes about 10 minutes, nearly all of it FTP (about 1.8 MiB/s
over wired Ethernet).

Without MakeWvFile, use the Convert route:

```powershell
python gps2mg3700.py -T now --duration 100 --gpssim .\bin\gps-sdr-sim.exe --name GPS100 --csv
#  IQproducer Convert: input ASCII1, the CSV, 2600000 Hz, normalizing OFF
python gps2mg3700.py --upload C:\path\to\GPS100.wvi --load --rf on
```

Check the gps-sdr-sim build with the sample ephemeris (expect 14 satellites and
a `t.bin` of exactly 50,960,000 bytes):

```powershell
.\bin\gps-sdr-sim.exe -e examples\brdc3270.26n -l 51.98,5.91,30 -t 2026/11/23,12:00:00 -s 2600000 -b 16 -d 5 -o t.bin
```

## Signal levels

Real GPS arrives at about −125 dBm per satellite. The MG3700A level is the
composite of all satellites, about 11 dB above one satellite with 13–14 in view.

| Situation | MG3700A level (composite) | Expected C/N0 |
| --- | --- | --- |
| Cabled into a passive-antenna input | −110 to −120 dBm | 40–45 dB-Hz |
| Cabled into an active-antenna input (15–30 dB LNA expected) | −95 to −100 dBm | 40–45 dB-Hz |
| Radiated into a receiver with a built-in antenna | calibrate: strongest satellite ≈ 45 dB-Hz | 40–45 dB-Hz |
| Sensitivity test | step down in 2–3 dB steps | until tracking is lost |

- Use a DC block when cabling: most receivers feed 3–5 V to an active antenna.
- For a sealed receiver, a passive ceramic GPS patch on a ground plane makes a
  good test antenna (same RHCP polarisation, broadside pattern). Lay it face
  down over the receiver, 2–5 cm apart, and put both in a metal box.
- Never radiate GPS outside your bench. At −110 dBm into a small antenna the
  signal is far below the real sky a few metres away; keep it that way.

## Pitfalls

- **Two skies on the modulator.** If memory banks A and B each hold their own
  pattern and both are routed to the I/Q modulator, and so to the generator
  output, the two patterns are added: two skies on top of each other. `--load`
  routes only the bank it loaded into (`PATWMOUT`). This is different from a
  `--long` pattern, where a single sky spans both banks; that is fine.
- **Real sky leaking in.** A receiver that also sees the real sky keeps its real
  fix, or mixes the two. Shield the receiver and cold-start it.
- **Time mismatch.** A simulated date that contradicts the receiver's clock gets
  rejected. Use `-T now`, or cold-start the receiver.
- **Future dates.** A simulated future date can push a receiver's stored time
  forward; some then misread the GPS week rollover and end up years off. See
  [Caveats](#caveats-read-this-before-you-connect-a-receiver).
- **Slow recovery after a session.** The receiver keeps the simulated position
  and (with `-T now`, re-dated) ephemerides as if current; a u-blox took about
  3 minutes to recover on the real sky. Cold-start it after every session
  (u-center: UBX-CFG-RST).
- **Loop too short for a fix.** A 10 s pattern shows tracking but no position.
  Use 90–100 s.
- **Normalizing on in Convert.** Convert then scales to RMS 1634 and peaks come
  within about 1 dB of clipping. Keep it off; the script scales to RMS 1500.
- **Long patterns clear memory.** `--long` (one pattern across memory banks A and B) deletes every
  loaded pattern.
- **MakeWvFile without its DLL.** `MakeWvFile.exe` needs `MG37WP06.dll` beside
  it; the script checks this.
- **Wrong `--rate` with `--bin`.** A raw `.bin` has no header; a mismatched rate
  plays the signal at the wrong speed and nothing locks.
- **Height.** `--pos` height is above the WGS84 ellipsoid; receivers usually
  show height above mean sea level, about 45 m less in the Netherlands. Expect
  the shown height to be a few metres to about 20 m lower still, varying from
  run to run with the satellite geometry. gps-sdr-sim puts no tropospheric
  delay in the signal, while the receiver still corrects for one, so it
  removes a delay that isn't there; that error ends up mainly in the height.
  Example on a u-blox: 50 m set gave −13 to −14 m shown (about 19 m low),
  150 m set gave 96 m (about 9 m low). A Stoton GN-801 on the same 150 m
  pattern showed 97 m, so both receivers see the same offset. The horizontal
  position stays within a few metres.

## The tools

| File | Purpose |
| --- | --- |
| `gps2mg3700.py` | The pipeline: ephemeris, gps-sdr-sim, scaling, MakeWvFile or CSV, FTP, load, RF setup. `--help` lists every option. |
| `rnx3to2gps.py` | Stand-alone RINEX 3 (mixed) to RINEX 2.11 GPS navigation converter |
| `mg3700clean.py` | `list` memories and hard disk, `unload` from ARB memory, `delete` patterns (asks for `yes`), `prune` empty package folders |
| `wvprobe.py` | Diagnostic used to find out which `.wvi` changes the instrument accepts |
| `bin/gps-sdr-sim.exe` | Windows x64 build of gps-sdr-sim (Takuji Ebinuma, MIT licence) |
| `examples/brdc3270.26n` | Sample broadcast ephemeris, 23 November 2026 (IGS data via BKG) |

Main `gps2mg3700.py` options:

| Option | Purpose |
| --- | --- |
| `--pos lat,lon,h` | Simulated position (default 51.62694,3.70028,50: Neeltje Jans) |
| `-t` / `-T` | Start time inside the ephemeris day / re-dated start time (`now` allowed) |
| `--duration s` | Length; default as long as one memory allows |
| `--eph file` | Ephemeris, RINEX 2 or 3, `.gz` allowed; omitted: local `brdc` file or BKG download |
| `--bin file` | Start from an existing gps-sdr-sim `.bin` (needs the matching `--rate`) |
| `--makewv path` | MakeWvFile.exe; default next to the script |
| `--csv` / `--upload file.wvi` | Convert route: write the CSV / upload a Convert-made pattern |
| `--load` | Load and select the pattern after upload |
| `--freq MHz`, `--level dBm`, `--rf on\|off\|keep` | RF setup after loading (defaults 1575.42, −110, keep) |
| `--host`, `--ftp-user`, `--ftp-pass`, `--port` | Instrument access (defaults 192.168.3.116, MG3700, password, 49153) |

## Anritsu's own GPS tool

Anritsu once offered free sample software for this, the "GPS positioning
pattern generation tool", described in the product introduction
[MG3700A-E-L-12, GPS positioning pattern generation tool](https://dl.cdn-anritsu.com/en-au/test-measurement/files/Product-Introductions/Product-Introduction/MG3700A_EL12200.pdf) (2012).
It was a Windows 2000/XP command-line program (`gen_gps_signal.exe` with a
`GpsParam.ini` parameter file) that read a broadcast ephemeris and wrote a
.wvi/.wvd pattern directly, for 4 to 8 satellites, an altitude of −1000 to
+1000 m, and up to 174 s per memory or 348 s over both, in steps of one 6 s
subframe. Loading was done by CF card or LAN and the front panel.

The presentation does not contain the tool, and it no longer seems to be
available: it could not be found on the Anritsu website or on the Anritsu
support download site (searched December 2026). If you have a copy, a
comparison with gps-sdr-sim patterns would be interesting.

Its usage notes match what was found here: cold-start the receiver, use one
pass of the pattern, and restart the waveform together with the cold start.

## Instrument interface (firmware 2.09)

Worked out from Anritsu documentation and Wireshark captures of IQproducer.

- **FTP:** VxWorks 5.5.1 server, factory login `MG3700` / `password`. Patterns
  live in `/hdd0/PACKAGE/<package>/<name>.wvi` + `.wvd`; the folder name must
  match the `Package` line in the `.wvi`. Folder listings include `''`, `.` and
  `..`. About 1.8 MiB/s over wired Ethernet.
- **Remote control:** raw TCP port 49153, commands end in CR LF, replies in LF.

```
LDPAT? WMA,"pkg","name"     -> ENABLE (or WVI_FILE_ERROR, NEED_LICENSE, EXIST, DATA_SIZE_ERROR)
*CLS
LDPAT WMA,"pkg","name"      then *ESR? -> 0
ESR2?                         poll until bit value 16 = load finished (about 20 MB/s)
*CLS
PAT WMA,"pkg","name"        then *ESR? -> 0
PAT? WMA                      -> "pkg","name"
PATWMOUT WMA|WMB|WMAB         which memory goes to the modulator
DMOD ON / FREQ 1575420000HZ / OLVL -110.00DBM / LVL ON|OFF
DELFILEWM WMA|WMB|LONG,"pkg","name"   unload (DELFILEWM ALL clears both)
DELFILEHDD "pkg","name"               delete from the hard disk
WMSPC? WMA, PATNUM? WMA, PATNAME? WMA,n (n from 0), HDDSPC?
```

- **ARB memory:** 2 × 1 GiB = 2 × 2²⁸ samples of 4 bytes; minimum pattern
  length 1000 samples.
- **`.wvd` format:** no header; per sample two big-endian 16-bit words: I in
  bits 13–0 plus marker 1 in bit 15; Q in bits 13–0 plus the RF gate in bit 14
  (1 = on). Two's complement, full scale −8192 to +8191.
- **`.wvi`:** CRLF text; `RMS Value` (true RMS, √(mean((I²+Q²)/2))) sets the
  output level calibration; the enciphered fields carry the licence signature.
- **MakeWvFile input:** a parameter file (`[Wave Info]`, `Package`,
  `Pattern Name`, `Sampling Rate`) and raw data of 6 bytes per sample: I and Q
  as int16 little-endian, then one byte of event markers and one byte of RF
  gate (both 1 in Anritsu's example).

## Credits and licences

- **[gps-sdr-sim](https://github.com/osqzss/gps-sdr-sim) by Takuji Ebinuma** does
  the real work: it generates the GPS L1 C/A I/Q samples. It is redistributed
  here (source in `gps-sdr-sim-win64/src/`, Windows build in `bin/`) under its
  own MIT licence (`gps-sdr-sim-win64/src/LICENSE`). See
  `THIRD-PARTY-NOTICES.md`.
- Razvan, on the time-nuts mailing list, for pointing out Anritsu's own GPS
  tool and its presentation.
- Broadcast ephemeris: IGS, via the [BKG GNSS Data Center](https://igs.bkg.bund.de/).
- Anritsu, MG3700A, IQproducer and MakeWvFile are Anritsu products and
  trademarks; their software is not included here.
- Everything else in this repository: BSD 2-Clause licence, see `LICENSE`.
