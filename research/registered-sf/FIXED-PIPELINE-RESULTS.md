# Bounded fixed pipeline: final ordinary results

## Final ordinary qualification

The restored cloud environment used the Arch Linux 7.3.8 kernel and Rust 1.100.1, pahole 1.32 and Debian QEMU 10.0.13 TCG. The Road C shim was built with Debian GCC 14.2.0 (the distro kernel and stock module were built with GCC 16.2.1, so do not equate absolute timings to earlier environments). All Road modes in each matched series used **the same binary**. Final source: `e5e9eda35de8321c1242eb1d221ffbf4a8a363a7` (source tree `4e26e81de2001363bb3b54391c1ef4f5c6e621fb`), module SHA256 `fbaad8dc71f9940fae39c4cfd7fb7cf669157fb1c80f72c8d90b32314fd36330` and [all 46 staged source hashes](pipeline-tested-sources.json). Stock module SHA256 `a60e0cbc2451d776dd68ba785f37690edac80d84c9212c2a268547e8ff371c40`. The 24-run development series is retained separately ([sparse](pipeline-development-sparse-small.json), [dense](pipeline-development-dense-small.json)); it did not pass the subsequent Road clean-remount gate, and is not final qualification.

Final matched series: **16 timed cycles / 1024 pwrite / 1024 fsync**, 2 rotations of each density and four modes. Each initial image is exactly the same within its density; actual fixed windows, predecessor-HOME stability witnesses, expected depth checkpoints (32 and 64), full logical DATA, native SI and bitmap, all unrelated physical bytes and complete independent Road image were checked. All 16 stock read-only reopens matched; 12 exact Road postimages. Measurements include native final close/drain. These are QEMU observations only.

| MFT | mode | mount/open ms | warm through close ms | full cycle ms | sum fsync ms | drain ms | written KiB / flushes |
|---|---|---:|---:|---:|---:|---:|---:|
| 77 | F4 serial | 284.85 | 719.18 | 1004.03 | 675.45 | 27.96 | 4384 / 325 |
| 77 | F4 wave | 272.68 | 500.12 | 772.80 | 461.79 | 26.18 | 4384 / 325 |
| 77 | F pipeline | 267.99 | 413.81 | 681.80 | 375.25 | 26.86 | 3888 / 137 |
| 77 | ntfs3 | 41.62 | 225.76 | 267.38 | 205.65 | 8.39 | 1532 / 65 |
| 1101 | F4 serial | 398.51 | 759.11 | 1157.62 | 718.83 | 25.10 | 4384 / 325 |
| 1101 | F4 wave | 336.88 | 548.39 | 885.27 | 508.89 | 26.17 | 4384 / 325 |
| 1101 | F pipeline | 394.14 | 502.25 | 896.38 | 459.47 | 27.24 | 3888 / 137 |
| 1101 | ntfs3 | 47.95 | 246.12 | 294.07 | 221.90 | 9.77 | 1536 / 65 |

Raw final records: [sparse](pipeline-final-sparse-small.json), [dense](pipeline-final-dense-small.json).

Paired warm pipeline/wave 0.863, 0.795 (median 0.829) / 0.886, 0.947 (median 0.916). All four warm pairs are faster; median same-trial relative time is about 0.829 sparse and 0.916 dense. Dense full cold elapsed did not improve: paired pipeline/wave 1.004 and 1.021. Paired warm pipeline/stock 1.946, 1.731 (median 1.839) / 2.275, 1.854 (median 2.065). Thus about 54% and 48% of stock throughput on this specific warm workload; no parity. Do not compare ratios of independent medians to paired ratios.

Deterministically **325→137 flushes (−57.8%)**, 4384→3888 KiB (−11.3%), against 65 flushes and ~1.5 MiB written by ntfs3. This reduction is not merely moving the wait out of the measured interval: the final drain is included and both durable WAL publication fences remain. A full closed native checkpoint occurs at the depth limit and at final drain. Native HOME completion and the full exact prior WAL check still cost operations; the mandatory full checksum DATA scan remains the cold bottleneck. A speculative S native-capacity failure currently drains a prior F before constructing the future FILE; delaying only that checkpoint until after the pure builder (but before any actual feasible S ownership exchange) is a remaining opportunity for capacity-fallback runs, not measured here.

Final ordinary functional [four independent volumes](pipeline-ordinary-regression.json): 84 pwrites, 82 fsyncs, 84 actual windows, 16 normal Road mount cycles including clean no-edit Road reopen phases and 4 independent stock native reopens. Both exact MFT densities, cross-extent overlapping updates, partial EOF physical suffixes, native-capacity fallback (17 S / 17 F in both pressure shapes), staged wide S (2047 pages), and real affected-page refault after clean page-cache eviction. Four full 128-MiB postimages exactly match native-independent model. The [worker test](pipeline-worker.json) uses four further ordinary partial/overlap/terminal writes and waits for four actual timer checkpoints; independent full native exact image and stock reopen. Total final: **17 exact Road postimages, 21 stock readonly reopens, 1112 pwrite, 1110 fsync**, separate from the development series. No new abnormal shutdown or recovery experiment; unclosed selected F still intentionally refuses mount. Keep opt-in and draft; not production-ready or main.
