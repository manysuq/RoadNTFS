# Separate Standard fixed DATA-only grouped collector

**Synthetic comparison candidate, not a production feature.** The prior staged Standard source and its earlier 24-run baseline remain intact in [standard-data-only](../standard-data-only/). This experiment changes neither E2 nor Strict nor Witness-S, and does not add native mutation, recovery or a writable gate anywhere else. The same opt-in, exact enrolled initial fixture, immutable native metadata and single allocated DATA sink apply.

## Architecture and invariants

The historical collector split a sorted writeback sequence at any logical gap, although its fixed DATA-only publication and member preflight already admit disjoint ordered members. In the 64-call revisiting workload, four writes per fsync produce 40 contiguous runs (40 batches/flushes) rather than the 16 user fsync groups. The separate [stage.py](stage.py) first checks the complete historical source manifest, then modifies exactly two files:

- Collector splits when the next page would overlap or move backwards, or existing capacity/member bounds require it. A monotonic forward gap starts another bounded member in the same batch, not another flush.
- A second independent folio-position preflight in Standard publication checks each aligned full-page range, checked addition, total logical bound and monotonic non-overlap. Before publication the existing `typed_buffered_commit` checks exact per-member slots and length, ordered non-overlapping logical ranges, owner/sequence/file parser, verified uptodate borrowed folios and their exact mapping and writeback state. Per-batch `standard_home`, `standard_controls` and complete live `origin_audit` checks remain, including the original exact census hit requirement. Every DATA page is still independently mapped; the existing physical preflight sorts and rejects duplicate addresses.
- `wf_data` creates all checked BIOs before submit, waits for all ordinary completion statuses, releases the referenced coherent buffers, then `standard_publish_locked` requires the existing checked flush. The original folio refs/writeback state are held until this function returns; a failure latches mapping and mount errors. No flush is removed from an admitted batch, and no completion can substitute for the fence. No data comes from unselected gaps.

The [independent shape model](planner_model.py) enumerates 5^6 short ordered, repeated and backwards sequences at four small cap/member tuples; validates bounded ordered batches and preserves the exact input sequence; rejects abstract duplicate/backwards/out-of-range members; reproduces the 40→16 workload count. Those are model checks, not claims to induce invalid VFS internals. The source checks against malformed plans remain in the kernel path.

## Actual matched execution

Linux 7.3.8-arch1-1, Rust 1.100.1, GCC 16.2.1, QEMU 10.0.13 TCG, native ntfs-3g 2022.10.3. Exact staged original/candidate source manifests and full module hashes are retained. The candidate is a separately built module; no actual disk, deployment or E2 module loaded. Each group/density cohort has three repetitions, with the old Standard, grouped Standard and stock distro ntfs3 arms cyclically counterbalanced from the **same seed bytes** (all nine within a cohort). Fresh 128 MiB regular file clones, 4KiB clusters, 512-byte logical sectors, same cache=none configuration, one 16MiB allocated file, sparse vs 1,024-bystander MFT. Every run submits the same 64 aligned high-entropy 16KiB writes (1 MiB, revisits included), matching fsync grouping and ordinary drain. The app also measures fstat; Standard deliberately freezes native timestamps while stock ntfs3 changes them. Therefore only the two Standard arms have identical full narrow semantics. Neither is a general NTFS substitute.

**36/36 actual writer runs passed**. All 24 Standard arms (12 old,12 candidate) had exact whole-image equality to a host oracle derived from the original native mapping pairs; all only modified the intended DATA bytes, including zero changes to all gaps, native SI timestamps, runlists, MFT, bitmaps, reserve, native empty log and private control bytes. Every arm passed independent host native target/reserve/bitmap checks and stock ntfs3 RO guest readback. Every Standard arm also reopened cleanly using its own module. All secondary reads/reopens left raw bytes unchanged. Separate smoke pair and controlled ordinary EIO tests retained, not counted as performance trials.

Warm wall time includes pwrite/fstat/fsync/ordinary drain; pwrite and fsync sums, mount wall time, guest CPU and drain are retained separately in [results.json](results.json) along with all individual observations. Throughput is 1 MiB divided by warm time, not device sequential bandwidth. Medians of the three runs per mode/density/group:

| Group | MFT | Arm | Warm ms | MiB/s | pwrite sum ms | fsync sum ms | Drain ms | Guest warm CPU ms | Flushes |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | sparse | old | 94.00 | 10.64 | 7.88 | 78.22 | 9.02 | 58.21 | 64 |
| 1 | sparse | grouped | 113.76 | 8.79 | 7.78 | 94.66 | 10.61 | 67.09 | 64 |
| 1 | sparse | ntfs3 | 93.76 | 10.67 | 8.44 | 77.36 | 7.00 | 32.70 | 65 |
| 1 | dense | old | 150.63 | 6.64 | 7.31 | 132.24 | 9.35 | 104.73 | 64 |
| 1 | dense | grouped | 141.95 | 7.04 | 7.46 | 124.89 | 9.45 | 95.56 | 64 |
| 1 | dense | ntfs3 | 107.20 | 9.33 | 9.35 | 87.50 | 8.03 | 37.35 | 65 |
| 4 | sparse | old | 72.68 | 13.76 | 6.52 | 57.76 | 8.55 | 46.44 | 40 |
| 4 | sparse | grouped | 51.92 | 19.26 | 6.60 | 35.51 | 9.10 | 34.37 | 16 |
| 4 | sparse | ntfs3 | 45.64 | 21.91 | 7.17 | 31.55 | 6.90 | 22.77 | 17 |
| 4 | dense | old | 101.92 | 9.81 | 6.69 | 86.14 | 9.12 | 73.29 | 40 |
| 4 | dense | grouped | 57.87 | 17.28 | 6.75 | 41.66 | 9.22 | 41.56 | 16 |
| 4 | dense | ntfs3 | 41.01 | 24.39 | 6.70 | 27.40 | 6.49 | 20.88 | 17 |

G4 reduces median elapsed time by 28.6% sparse and 43.2% dense compared to old Standard, and wins all three paired repetitions in both densities. It remains 13.8% and 41.1% slower by elapsed time than stock medians. Exactly 40→16 DATA batches and flushes while still publishing 40 members and 256 pages, all 1 MiB of physical writes; stock performs 17 flushes and median 1152 KiB writes. G1 has no extra monotonic gaps in an fsync group, so both Standard versions still issue 64 batches/flushes and 1MiB writes. The grouped candidate observed a 21.0% sparse elapsed regression (124.48/97.02/113.76ms vs 116.39/94.00/92.16ms paired); dense medians improve 5.8% but one repetition regresses (141.95/179.85/137.04ms vs 142.15/153.16/150.63ms). Actual read/write/flush and CPU timing also varies in the guest; the data does **not** establish a universal speedup or explain the G1 regression. Keep this a separate candidate pending phase diagnostics and additional comparable measurements.

Mount/open remains expensive, grouped sparse/dense g1 medians 162.47/247.49ms versus 36.72/38.74ms stock. G4 grouped 140.50/203.06ms versus 41.18/34.77ms stock. Do not mix mount with warm writing. The next step is separately instrumenting complete home/control/census/map/submit/fence and the native empty-log mount scan, then choosing an observed bottleneck; no stale authority or skipping live byte comparisons.

## Ordinary device failures

On four fresh synthetic clones (sparse/dense × targeted second-member normal write EIO / final checked flush EIO) [fault.py](fault.py) verified the first and repeated fsync plus the next write returned EIO and final summary reported rc=-5, zero acknowledged batches and pages. All 128 MiB except the eight intended DATA pages exactly match the original image, with native records/reserve/bitmap unchanged. On the controlled write error, the first four pages became new and the failed second member remained old; on the flush error all eight DATA completions wrote new bytes but the batch still reported no durable success. Stock RO guest independently read the actual allowed bytes, with no change to the image. No crash, power-loss, malicious image or unclean recovery tests; no guarantee of exact old/new unacknowledged payload after a real power loss.

## Reproduce

Use the verified synthetic guest lab and exact distro toolchain from the original Standard workflow. Stage the candidate separately with `python3 -B research/standard-data-grouped/stage.py --out /fresh/stage`, build both historical and candidate modules against the same distro headers. Run `research/standard-data-only/compare.py --module /old/rust_ntfs.ko --candidate-module /new/rust_ntfs.ko --density sparse dense --trials 3 --fsync-group 1` and repeat for group 4. Run `research/standard-data-grouped/fault.py --module /new/rust_ntfs.ko` for explicitly controlled normal device EIO. The runner constructs only new regular-file synthetic images. Use `collect_results.py` to validate and retain log rows; the out-of-tree baseline/hashes are checked rather than inferred from mode names.
