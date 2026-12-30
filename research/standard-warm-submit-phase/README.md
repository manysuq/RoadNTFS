# Warm submit / checked fence / frontend phase diagnostics

Starting draft #107 `cff6caca86476a7d105b45b388c8b04050d86c8c` (cold capture).
Separate study on the exact tested conditional NORMAL fast stage with
explicit cold wave opt-in. No production/default source or main changes,
no real device, strict terminal/recovery/E2 or power-cut claim. Ordinary
filesystem contract assumes no outside raw/metadata writer.

Exact predecessor 57-file staged manifest checked against committed cold
capture source; independently regenerated on Pi, cloud byte equal.
Diagnostic candidate staged manifest SHA-256
`9cb3f7eeaf3e3cdb1e5d8b5e1fe2fc6bee4bfabc640757a4e918492f48e29248`.
Only four C files changed (`vfs.c`, `pool_map.h`, `guest_swap_kernel.h`,
`standard_kernel.h`); all Rust and original independent mapping/control
checks unchanged. Exact signed lab from predecessor already verified
151 packages/630,305,412 bytes and signing keyring (proof SHA
`999d592fe59d07c6d216123f98f08e9c40089aad93471decf428aa502d340b55`).
Linux 7.3.8-arch1-1, Rust 1.100.1, GCC 16.2.1, QEMU 11.1.4 TCG,
native ntfsprogs 2026.11.30. Actual Kbuild MODPOST, link, BTF pass;
inherited objtool diagnostic remains, no new frame-size warning
(not a full kernel stack-bound proof). Tested module SHA-256
`2975c3a8c2b610781f2450de78b758f6ab74c52ee1cd130b2c083aa23b201f44`.

## Exact measurement boundaries

One diagnostic module, same fast flags, same cold wave, fresh same native
seed/app executable in each cyclic matched cohort. Default retains
existing successful-batch `STANDARD_WB` info message; explicit
`standard_quiet_wb=1` suppresses **only this observational info line**.
Aggregate actual checked publication, error, session, raw and native
independent oracles remain. All new counters are observational,
lock-protected sink/publication fields and atomics for front-end fields
outside write_lock. No clock value or tracing decision feeds mapping,
authority, I/O, error, durability or ACK. On failure existing error
return/latch and all completion/fence ordering unchanged.

Important: QEMU boot loglevel=7, but benchmark guest sets
`/proc/sys/kernel/printk` to **3** before measured mount. Per-batch
info traces in previous timings were kernel ring-buffer output, **not**
serial console writes inside measured work. Quiet compares ring-buffer
logging overhead only (all summaries available after ordinary drain).
Any elapsed differences must be interpreted in light of actual storage
submit/wait/fence variability, not asserted as causal from logging alone.

Warm sink phase boundaries: guard (incl. session sink check), independent
map+sort, block refs, BIO build, buffer lock, copy, submit plug, wait all
completions, cache uptodate/error publication, cleanup. Actual checked
fence separate; publication inclusive of old home/control, first full
census/map, per-member proof, wait/flush and terminal ACK. Frontend pwrite
lock/admit/generic pagecache/sync and fsync lock/write+wait/latch spans
not independent from nested publication. Do NOT sum inclusive parent
and child times. Successful measurement rows require actual counters and
independent exact raw/native/RO/reopen; zero invalid/false ACKs.

These timings have a few clock calls per batch rather than per-page
fine-grained timers, and both Road variants execute identical diagnostic
code. Stock arm is contextual uninstrumented native NTFS3: it also
updates timestamps/native metadata and can issue one extra flush. No
claim of identical durability contract or general filesystem throughput.

## Actual no-write and matched controls

13/13 no-write admissions repeated on this exact diagnostic module,
including actual dense cold wave read completion EIO, scratch-only
shadow negative and flag combinations, whole synthetic images unchanged.
6/6 smoke (trace, quiet, stock; sparse/dense) and 36/36 final matched
ordinary rows (three full order rotations per density/group). 24/24
Road whole-image exact independent raw expected user DATA oracle and
fresh Road reopen, 36/36 independent native named-file/reserve/bitmap
and stock native readonly validation. 960 actual Road checked device
flushes and ACKs, 24 first full warm census and 936 prior conditional
NORMAL omitted repeat census; 24 independently qualified full maps,
6,144 independently checked user DATA pages, no pending/error/mismatch.
Stock 12 timed rows perform 492 flushes (65 g1 / 17 g4, not the same
durability/metadata contract). Every Road mount/reopen repeats the
complete previously verified cold-wave admission. Timing includes
ordinary close/drain, not VM boot.

### Same-host warm/mount medians (ms)

| cohort | trace warm | quiet warm | stock warm | trace mount | quiet mount | stock mount |
|---|---:|---:|---:|---:|---:|---:|
| sparse g1 | 106.837 | 92.686 | 98.669 | 80.010 | 65.064 | 36.651 |
| dense g1 | 93.302 | 111.920 | 91.250 | 83.658 | 124.438 | 32.417 |
| sparse g4 | 56.682 | 63.559 | 55.011 | 73.246 | 79.342 | 35.506 |
| dense g4 | 70.534 | 53.057 | 50.281 | 133.916 | 98.811 | 44.498 |

Default traced Road warm diagnostic medians relative to stock:
+8.3%, +2.2%, +3.0%, +40.3%; quiet wins 8/12 trace pairs, but only
2/4 cohort medians. Quiet-vs-trace differences are substantially larger
than measured ring logging time and reverse by density/group. No
stable quiet performance improvement or uniform NTFS3 parity. Retain
all rows including the large 280.092ms dense quiet g1 outlier, no
post-hoc exclusion. Stock is contextual and uninstrumented; the clean
prior 64-run matrix remains separate performance evidence.
Road still performs full cold admission which stock does not duplicate.

### All warm pairs (ms), trace / quiet / stock

| cohort | trial 1 | trial 2 | trial 3 |
|---|---:|---:|---:|
| sparse g1 | 97.832 / 92.686 / 97.838 | 107.748 / 87.042 / 98.669 | 106.837 / 94.465 / 123.543 |
| dense g1 | 95.066 / 84.763 / 114.748 | 89.589 / 280.092 / 91.250 | 93.302 / 111.920 / 89.253 |
| sparse g4 | 95.252 / 49.707 / 67.868 | 56.682 / 63.559 / 50.202 | 55.266 / 71.210 / 55.011 |
| dense g4 | 54.261 / 49.997 / 47.908 | 70.534 / 53.057 / 66.486 | 79.915 / 55.898 / 50.281 |

### Backend measured phase medians (ms)

| cohort mode | map | pinned refs | BIO build | copy | plug/submit | wait all | checked fence | total sink | publication | info trace |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| sparse g1 trace | 0.345 | 3.519 | 0.828 | 1.856 | 3.979 | 23.813 | 25.723 | 34.273 | 73.557 | 1.055 |
| sparse g1 quiet | 0.336 | 2.552 | 0.717 | 1.786 | 3.459 | 17.360 | 23.529 | 28.182 | 66.344 | 0.017 |
| dense g1 trace | 0.329 | 2.748 | 0.740 | 1.872 | 3.503 | 17.838 | 22.994 | 27.903 | 64.126 | 0.957 |
| dense g1 quiet | 0.354 | 2.547 | 0.968 | 1.885 | 3.710 | 21.594 | 27.705 | 32.647 | 73.760 | 0.021 |
| sparse g4 trace | 0.320 | 2.268 | 0.522 | 2.255 | 2.474 | 6.876 | 9.223 | 15.176 | 30.598 | 0.720 |
| sparse g4 quiet | 0.226 | 2.111 | 0.525 | 1.721 | 2.634 | 8.915 | 10.823 | 18.841 | 40.744 | 0.017 |
| dense g4 trace | 0.302 | 2.781 | 0.557 | 1.893 | 2.662 | 10.965 | 12.118 | 21.205 | 43.913 | 0.385 |
| dense g4 quiet | 0.222 | 2.277 | 0.573 | 2.010 | 2.452 | 6.107 | 8.528 | 14.040 | 30.481 | 0.011 |

Publication includes backend sink, checked fence and all prior authority
checks; total sink excludes checked fence. Trace outside publication,
still before wb release. Subphases are inclusive elapsed (not CPU-only).
Plug/submit + wait all + checked fence are the largest hot-path
components; copy, map, BIO allocation and logging are small in this
1MiB workload. Retain exact original buffer coherency checks and folio
lifetime. No evidence here justifies rewriting sinks or removing any
checked flush. Direct BIO on file folios without corresponding coherent
native block-cache update/invalidation would need a separate proof
against stale buffer/folio/read aliases; not attempted.

### Frontend phase medians (ms)

| cohort mode | pwrite admission | generic pagecache | pwrite frontend total | fsync write+wait | remaining fsync outside publication+trace |
|---|---:|---:|---:|---:|---:|
| sparse g1 trace | 1.738 | 7.739 | 10.041 | 80.474 | 5.142 |
| sparse g1 quiet | 1.631 | 7.007 | 8.705 | 71.729 | 4.689 |
| dense g1 trace | 1.627 | 6.379 | 8.049 | 69.912 | 4.716 |
| dense g1 quiet | 1.557 | 8.005 | 9.661 | 81.376 | 7.577 |
| sparse g4 trace | 1.701 | 7.498 | 9.063 | 34.853 | 3.534 |
| sparse g4 quiet | 1.444 | 6.065 | 7.581 | 44.296 | 3.523 |
| dense g4 trace | 1.513 | 6.848 | 8.446 | 47.937 | 3.737 |
| dense g4 quiet | 1.663 | 6.147 | 7.917 | 33.727 | 3.581 |

Remaining fsync is per-run elapsed difference, not isolated pure CPU
and not necessarily all writeback scanning; aggregates/lock wait
retained in raw rows. Small map/identity costs do not justify skipping
checks. Next representative workload: 16MiB sequential fixed DATA
128×128KiB ordinary pwrite, fsync per 1MiB and whole-file; explicitly
measure internal bounded batch splits (max 2048 pages) and actual
checked ACK/fences, all raw/native/RO/reopen independent oracles. Same
old exact baseline/fast and contextual stock, non-warm-instrumented
fast candidate for clean result. Larger workload can expose whether
per-page planning, copy or cache pinning becomes material. Do not
generalize microbenchmark timing to full NTFS writes.

## Checked quiet-mode error controls and decision

10/10 actual repeated ordinary error suite on exact warm diagnostic
module with optional quiet flag and cold wave: sparse/dense write
completion and checked flush EIO before first publish and after one
fully qualified successful publication; targeted actual ordinary
read completion EIO after qualification. Failed batches no ACK,
latched repeat fsync/pwrite EIO, successful prior group preserved;
only independent allowed intended user DATA changes, native ownership
and bitmap/reserve and stock readonly actual bytes verified. No
power-cut recovery claim. Quiet suppression does not stop terminal
errors, actual I/O status or aggregate diagnostics.

Retain a diagnostic study and optional trace choice, **not** a
performance default or new writer architecture. No evidence that
quiet output or first-map/FFI rewrite eliminates the measured
dominant I/O wait and checked fence. Next full-size fixed DATA
comparison, no warm instrumentation in speed arms. Retain all
previous proven checks; do not loosen block cache coherence merely
to reduce the copy count.

Complete result rows [results.json](results.json), 152,685 bytes,
SHA-256 `3e27e2a1bb181efc33677ddea6e9477fccf3892e15cb2fa3fd9da7789259695f`.
Actual raw evidence checkpoint `RoadNTFS-107-warm-submit-evidence.tar.zst`
(154,528 bytes), SHA-256
`28420ff263cae07e54cfa1eac61bf42bd158718f7fe3a840d5e0e85c8ed26312`,
contains full signed toolchain proof, matched logs, source manifests
and compiler output, admission/EIO and raw timings. Raw archive
retained separately; no binaries/images committed.
