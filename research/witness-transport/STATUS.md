# Development checkpoint — interrupted by cloud reset

The separate transport module and matched runner were built successfully
against the same Arch 7.3.8 / Rust 1.100.1 / QEMU TCG kit as #66 and #67.
The clean shadow runner reached both sparse and dense synthetic fixtures.
Sparse completed its full oracle/native readback/clean-reopen control
before the runner moved on to dense. The dense writer reached its clean
shutdown counter print, but the cloud executor went offline before its
independent readback/reopen and the paired timings could be collected.

These are the two observed **shadow writer counters**, not a performance
comparison. Shadow includes additional validation reads outside the
corresponding measured segments. Raw logs/runtime files were lost or no
longer accessible on the offline environment.

| Fixture | Old read group ns | Vote ns | D completion ns (before fence) | All fence ns | Old reads | Read groups | D decisions | Warm fences |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sparse | 13304800 | 306732 | 46306308 | 73546260 | 256 | 64 | 64 | 72 |
| dense | 15842050 | 85612 | 31374723 | 67152044 | 256 | 64 | 64 | 72 |

This confirms the intended guest operations were reached, without evidence
of elapsed-time improvement. In particular the D completion timer is
separate from the fence; its size in these functional runs argues for a
proper sequential control, not a conclusion based on inclusive counters.
The paired sequential/wave/stock matrix is **not complete**. No crash
qualification, atomic capability, real disk, or changed normal driver.
The previous measured scorecards remain #66/#67.

Per the bounded assignment, work stops on this second cloud reset. Resume
only in a stable isolated cloud environment, run both shadow controls
through independent native readbacks and clean reopens, then run the
paired matrix with the same instrumented sequential/wave module. Do not
substitute shadow times for ordinary app timings.

## Resumed using persistent source development and disposable cloud tests

After the earlier reset the public branch was cloned onto a separate Raspberry Pi checkout. The Pi held source, ordinary Git commits, and cleaned result checkpoints only. A fresh cloud clone built and ran the two shadow controls and all 24 paired ordinary runs. Both terminal PASS markers and all 26 independent native checks were collected. The measured result is now [RESULTS.md](RESULTS.md), backed by the matrix marker and individual paired checkpoints. This does not qualify atomic durability.
