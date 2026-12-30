# Aggregate ordinary I/O phase diagnostic (not a speed comparator)

Base: `b4721a5fb651c3c0c43b62159c7091f3cff694a1` read-window stage. Separate read-only module parameter `standard_io_phase_profile=1` requires the existing opt-in NORMAL Standard contract. No changes to its authority, default settings, map proof, folio selection, DATA bytes, writeback, checked flush, or restore logic. No new strict/crash-safety claim. Never exercised a real device.

## Method and evidence
Exact Linux 7.3.8 signed Arch lab, QEMU synthetic 128 MiB regular-file NTFS clones, identical previous workload/oracle. `stage.py` reconstructs and SHA-checks the prior stage then changes only four files. Pi/cloud staged manifest SHA256 `0afba969347a5192c336422aa93d264394e3ee7dd66046c43877c3e8e15f32b2`, signed Kbuild module SHA256 `716955490ed262f68d32e2ccbc9eafa2e9079d5ada79f2a781ee8e57a0ba695b`. Kbuild succeeded, no new stack-frame error; existing compiler warnings/objtool warning retained in raw log. Diagnostic counters are serialized under the existing mount writer for scalar/wave reads, and sole pinned target inode writer lock for ordinary write admission/folio callbacks. Scalar bulk callback is scoped to the current synchronous parser caller, not any other concurrent task. Timing uses nested monotonic wall intervals, not a pure device-latency or CPU attribution; no comparison versus uninstrumented benchmark and no cross-run smoke mixing.

16 actual rows on final module: 8 exact no-write read rows (2 trials each sparse/dense seq/random, w128); 8 exact write rows (2 each sparse/dense g8/g128), full raw/native/RO/reopen checks and 72 actual selected/drained checked batches. All read rows image unchanged and zero DATA ACK; all write rows exact DATA result, native read-only and Standard reopen independent checks; no profile counters on reopened read-only admission. No real power loss exercised. Early 3 smoke rows on superseded instrumentation omitted.

Median ms across the two repetitions (instrumented only):

| Density/16 MiB sequential | whole cold phase | wave lock hold | map | BIO construction | submit + wait |
|---|---:|---:|---:|---:|---:|
| sparse | 75.280 | 20.736 | 3.161 | .950 | 16.032 |
| dense | 86.937 | 24.762 | 3.770 | 1.069 | 19.244 |

Each had exactly 32 waves, 4096 selected pages, no scalar read. The whole-phase residual includes VFS page acquisition, scheduling and user copy; this is not all device wait.

| 256 random cold 4 KiB reads | whole cold phase | scalar total incl mount lock | parser cached interval | synchronous bulk transport | map |
|---|---:|---:|---:|---:|---:|
| sparse | 73.568 | 65.850 | 62.261 | 61.738 | .670 |
| dense | 75.147 | 66.403 | 62.146 | 61.625 | .855 |

All 256 reads used the ordinary singleton path: 256 bulk calls exactly 1 MiB, no fallback, no write, no extra sectors. The measured bulk interval includes transport overhead and wait; no inference that this is NVMe latency. Eliminating parser checks would not materially fix this serial workload.

| 16 MiB write | admission | generic_perform_write | write_begin | grab (allocation + insertion / lookup + lock) | WB wait | write_end |
|---|---:|---:|---:|---:|---:|---:|
| sparse g8 | 1.574 | 101.592 | 66.056 | 65.191 | .239 | 5.873 |
| dense g8 | 1.421 | 81.759 | 47.218 | 46.540 | .213 | 6.278 |
| sparse g128 | 1.238 | 79.524 | 45.940 | 45.209 | .185 | 4.667 |
| dense g128 | 1.101 | 81.762 | 46.213 | 45.391 | .199 | 4.674 |

Each performed 128 aligned 128 KiB pwrite calls and 4096 order-0 begin/end pairs. No cold DATA read; ordinary accepted bytes != persistence ACK, same original checked flush path. `generic - begin - end` includes the user-copy loop, VFS throttling, and scheduling and is NOT pure memcpy. Grab is the dominant measured interval (55–64% of generic) but not yet separated into allocation versus cache insertion/locking. Pursue bounded order-0 page allocator experiment only with ordinary kernel cache insertion/charging, existing 4 KiB write and error semantics, original fallback, explicit opt-in and separate comparative matrix. Larger mutable folios have major additional per-page dirty/refill/WB invariants and are not an automatic toggle.

Compact machine-readable rows `results.json` SHA256 `bc17e1d3a3a5e0b5e9adba506a18b2d2c8c78fdb64887583b4cd0220cb4c9df0`. Raw archive (Library) SHA256 `32a1c903eea3a32f6e9c6c253338084beceeac426430740480554195d15d3833`, 65115 bytes.
