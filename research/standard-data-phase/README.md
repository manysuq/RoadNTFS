# Separate phase timing, not a performance replacement

Two separately instrumented modules are derived from the exact old and grouped Standard DATA-only source manifests. Only `standard_kernel.h` changes. Kbuild, Rust and kernel are identical to the earlier clean synthetic experiments. The timing fields are not inputs to admission, mapping, completion or acknowledgment; the original checks, bounded writeback and checked fence are unchanged. Mount phases aggregate home, origin derive, clean-volume, empty native log, control and census; each publication aggregates home, control, full live census, independent target mapping, DATA submit/wait and checked flush. Timers report once on successful admission and at shutdown, not per phase in the hot path.

Run `stage.py --baseline --out /fresh/old-profile` and `stage.py --out /fresh/grouped-profile`, then build with the same signed distro toolchain. Use the existing Standard comparator with `--phase-profile --module /old-profile/rust_ntfs.ko --candidate-module /grouped-profile/rust_ntfs.ko --density sparse dense --trials 2 --fsync-group 1` and repeat for group 4. Every instrumented writer must emit all phase reports, total phases bounded by wall time, and the same ordinary flush count as its non-profile version. All earlier independent raw image, native RO readback and clean reopen checks remain.

**Actual 24/24 normal writer runs** (16 instrumented Standard, eight stock) passed; same seed cloned in each six-run cohort, both order rotations counterbalanced as far as two trials allow. All 16 Standard whole-image oracles and clean reopens passed, all 24 native stock RO and host target/reserve/bitmap checks passed. Only generated 128 MiB regular-file images; no real media, E2, production or crash recovery qualification. Retained all raw data in [results.json](results.json) and exact separately staged source hashes. The measured phase walls include timer and call overhead, so these are diagnostic observations rather than replacements for the prior [36-run noninstrumented matrix](../standard-data-grouped/results.json).

Medians (two observations per measured arm), aggregate ms across the workload. 'Total' is time inside Standard publication; app warm time includes other VFS work, user calls and drain, and individual medians need not sum to the median total.

| Group | MFT | Arm | Home | Control | Census | Target map | Submit/wait | Fence | Total | Warm |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | sparse | old | 3.27 | 21.14 | 6.71 | 0.15 | 26.75 | 21.55 | 79.70 | 108.75 |
| 1 | sparse | grouped | 3.30 | 20.59 | 6.42 | 0.18 | 25.88 | 18.29 | 74.78 | 99.16 |
| 1 | dense | old | 3.46 | 21.17 | 50.29 | 0.22 | 27.40 | 20.59 | 123.30 | 150.21 |
| 1 | dense | grouped | 3.13 | 21.57 | 44.74 | 0.26 | 24.47 | 19.79 | 114.08 | 138.10 |
| 4 | sparse | old | 2.26 | 12.58 | 4.17 | 0.16 | 17.96 | 12.52 | 49.81 | 70.91 |
| 4 | sparse | grouped | 0.87 | 5.49 | 2.16 | 0.18 | 14.04 | 8.44 | 31.26 | 53.97 |
| 4 | dense | old | 2.20 | 12.97 | 31.46 | 0.15 | 22.53 | 17.27 | 86.70 | 110.33 |
| 4 | dense | grouped | 0.82 | 6.32 | 13.00 | 0.17 | 12.99 | 7.54 | 40.95 | 60.66 |

The largest density-dependent phase is complete live ownership census. In grouped dense g1 it consumes 44.74 ms (about 39% of internal publication wall); the independent DATA target mapping is negligible. Sparse is different: repeated complete control reads and actual DATA I/O/fence dominate. With g4's improved 16 batches, dense still spends about 13 ms on census. The grouped g1 sparse regression seen in the earlier noninstrumented matrix does not reproduce in this small diagnostic cohort; that does not prove a regression fixed.

Mount is a separate issue. The empty native log verification alone consumes 94–119 ms in these medians, plus dense initial census roughly 62–100 ms. For grouped g1 sparse/dense, mount/open 154.46/200.16 ms, log 108.38/99.53 ms; for grouped g4 sparse/dense, mount/open 148.61/232.84 ms, log 99.98/93.88 ms. Earlier stock starts much faster. Do not mix this with warm throughput.

Next experiment: for dense census, stage the immutable complete canonical logical-to-native MFT group schedule at initial full qualification, coalesce only contiguous exact groups, keep a full static context byte key, compare that key before schedule use, retain exact coherent live byte comparison/read errors, special protected-group checks, complete live bitmaps and original final key. No stale certificate, permanent cache pin, new write authority, or omitted check. For mount, separately consider coherent batched exact empty-log reads after deriving complete allocated initialized run coverage once; that is not part of this phase experiment.
