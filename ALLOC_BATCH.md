# Opt-in ordered allocation batch I/O

This experimental modifier `experimental_batch_alloc` is accepted only with
`experimental_journal` on a writable prepared synthetic volume. It does not
turn on writes by itself. Read-only default and the existing serial allocation
mode remain unchanged. No journal on-disk format changes and no barrier
removal. Same old/new checksummed payload, PREPARED, dirty flag, ordered
phases, COMMITTED, clear dirty/CLEAN. Serial recovery understands the exact
same log pictures. This is not a native NTFS `$LogFile` writer or a production
ready filesystem; never use these tests on a real block device or user data.

Kinds 46/55/56 (bulk allocation growth/direct resident promotion/large
extension) and 47/48 (large-map lifecycle) opt into an existing bounded
heap payload workspace `(N+5)*4096` (maximum 69632 bytes). C explicitly
passes its length; Rust validates exact one-block or full-workspace length
before creating the temporary slice. The preflight/cache refresh areas
still use only the first 4096 bytes; all ownership, old-map and recoverability
checks unchanged. Both old/new payloads are submitted in two contiguous
runs, with existing durability flush before publishing PREPARED. The dirty
marker stays a separate durable write. Initialized data targets are submitted
as one bounded group, not serial calls per block. For growth, flush then
reserve native bitmap bits, flush then group FILE and parent I30 targets.
For release, flush retained data, group FILE/parent and flush before clearing
any bitmap bits. Immutable released data or unchanged bitmap witnesses are
never written. All groups wait for every buffer completion; group errors may
leave an arbitrary subset of complete/torn target sectors, hence require
exact recovery checks. Within-group ordering never assumed in the journal
protocol. Legacy operation kinds and one-block serial fallback retain their
original code path. No speculative flushing, fsync weakening or writeback
acknowledgment before custom journal commit.

## Verification methodology

`RNTFS_CPUSET=8-9 python3 scripts/batch-phase-test.py` uses only freshly
created private regular QEMU image clones in their own guarded temporary
directories. Replays failed batch transactions using **serial** mount to
verify identical log format. Sector-target fault injection verifies every
prior phase is durable and later phases are untouched, permits arbitrary
old/new sector subsets inside failing phase, and requires exact whole-volume
old state after replay (outside reserved journal payload). Independently
verified raw allocation ownership, map, FILE/FN/I30, bytes/zeros and exact
stock ntfs3 remount. Rust fault model exercises non-prefix completion masks,
reverse completion, torn sectors and unchanged witnesses, alongside standard
before/after/torn write/barrier and repeat-undo suites. Tests stop if 4 GiB
host free space threshold reached; no host mounts, sudo, host modules,
system changes or real user data.

## Benchmark methodology

Six interleaved fixed-seed rounds; fresh byte-identical private synthetic
64 MiB image for each trial, prior one-cluster 708-byte file with nonzero
stale data in the independent selected free suffix. Guest QEMU TCG, two
vCPU pinned to host logical CPUs 8–9, 768 MiB RAM, identical Arch 7.3.8
kernel, raw virtio device with `cache=none`. Timed only one actual ftruncate
from 708 bytes to 45389 (12 clusters) + fsync + syncfs, using O_DSYNC FD,
CLOCK_MONOTONIC, no guest boot or native verification in timing. Capture
ftruncate, fsync, syncfs durations separately, guest virtual-block read/write
requests, write sectors and flush requests from /proc/diskstats. Compare
exact prior serial module SHA, opt-in phase batch module and stock kernel
ntfs3. Separate staged serial trial grows 1→2→3→4→12 with same final logical
bytes, but four application ftruncate calls; not a same-syscall timing
comparison. All outputs verified against independent NTFS readers and
native allocation geometry (Rust also exact raw initialized bytes, including
slack, and native bitmap changes). Stock ntfs3 has different native caching,
initialized-size and journal semantics; identical user-facing syscall
workload does **not** make its durability guarantees equal to this custom
full-picture proof. Virtual I/O counts do not directly measure NAND writes.
Host concurrent workloads and TCG make absolute durations variable; use
median and range, not a generic filesystem throughput claim.

## Results: truncate workload, six trials each (24/24 independently verified)

| Mode | Median / range ms | Median ftruncate ms | Write I/O requests | Write sectors | Flush requests |
|---|---:|---:|---:|---:|---:|
| Prior serial | 51.410 / 48.768–52.722 | 46.962 | 62 | 416 | 10 |
| Ordered batch, opt-in | 49.929 / 46.740–51.290 | 45.941 | 22 | 416 | 10 |
| Stock kernel ntfs3 | 16.268 / 15.633–17.609 | 4.436 | 8 | 48 | 2 |
| Prior serial, four growth calls | 136.953 / 130.355–158.837 | 132.344 | 164 | 1016 | 37 |

Batch reduced virtual-device write requests by **64.5%** with exactly the
same 416 512-byte write sectors and 10 flush requests (median and all rounds).
Latency median improved only 2.9%; overlapping ranges, so no claim of a
robust speedup. Stock ntfs3 is about 3.07× faster for this user-visible API
workload, but raw independent native DATA records in all six trials retain
`initialized_size=708`, `logical_size=45389`, `allocated_size=49152`, unlike
the prototype's initialized 45389 bytes with fully zeroed physical slack.
Native therefore does not perform equivalent physical initialization or
full custom journal picture writes. The four-call comparison shows why
atomic bulk allocation matters, but is deliberately not called equivalent
one-syscall timing. Full data: `results/alloc-batch-benchmark.csv` and `.txt`.

## Completed correctness evidence

107 runnable models pass with integer overflow checks enabled (two previous
ignored), including new exact group-boundary and reverse/arbitrary batch
completion/alternating-sector tests. Eight real opt-in success cases (kind46,
55/56, newly created file first full write, large retain/parallel O_APPEND,
tail release and actual O_TRUNC) independently verify exact native geometry,
logical data, physical slack, ownership, allocated bits and mount/reopen.
57 actual sector-target I/O fault cuts across all five batched kind families
and both growth/release orders completed with all prior phases durable,
future phases untouched, and exact whole-volume serial recovery. Six
additional mixed-sector synthetic images across all mutable plan targets also
recover exactly. The first attempted fault suite stopped on an unrelated
kernel TCG `enqueue_task_fair` panic before any module or guest test ran;
failed image SHA was byte-identical to seed. Preserved crash log and reran an
entire fresh suite to exit 0, without retry. Harness permits only bounded
pre-test/pre-module kernel-panic retries with every image SHA unchanged;
never retries a real driver/test error. Reports `results/alloc-batch-model-tests.txt`
and `results/alloc-batch-phase-checks.txt`.

## Equal initialized-payload pwrite comparison

An additional six fresh interleaved rounds per mode (18/18 independently
verified) uses one actual complete **45389-byte pwrite starting at offset 0**
with the 708-byte old prefix unchanged and deterministic nonzero bytes for
all newly exposed positions, O_DSYNC, followed by fsync+syncfs. Same guest,
identical seed per trial, timings and I/O counts as above. Native raw NTFS
DATA in all six trials now has `initialized_size == logical_size == 45389`
and allocated size 49152. It no longer relies on lazy uninitialized tail.
Rust final physical initialized bytes, zero slack, allocation owners and
bitmap all independently verified; both drivers identical logical payload.

| Mode | Median / range ms | Median pwrite ms | Write I/O requests | Write sectors | Flush requests |
|---|---:|---:|---:|---:|---:|
| Prior serial | 51.351 / 48.231–52.314 | 47.266 | 62 | 416 | 10 |
| Ordered batch, opt-in | 47.566 / 46.212–49.400 | 43.661 | 22 | 416 | 10 |
| Stock kernel ntfs3 | 18.866 / 17.858–23.375 | 16.360 | 11 | 144 | 3 |

Batch reduced median elapsed time by 7.37% here, not a generic filesystem
speed claim. Native still roughly 2.52× faster with identical initialized
logical data but a different on-disk logging/snapshot and durability model.
Full Rust pictures, zero slack and flush ordering unchanged. Reproduce
`RNTFS_CPUSET=8-9 python3 scripts/bulk-bench.py --baseline-sha <verified
prior module SHA> --rounds 6 --workload write --output alloc-batch-write.csv`;
place an exact prior module in private `tmp/bulk-bench-baseline.ko` and use
an unused CSV name. See `results/alloc-batch-write.csv` and `.txt`.

An extra preflight forged free-candidate owner alias was refused without
any image mutation (complete SHA unchanged). Additional attempted live
post-COMMITTED calibration based on guest write-I/O ordinal 21 did not
inject an error (the guest completed cleanly because QEMU merges requests
further). This is not counted among the 57 verified fault cuts; the unchanged
COMMITTED/CLEAN finalization protocol is covered by the full all-cut model
and prior serial actual tests. No unverified benchmark guest mode shipped.

Guest-only dynamic profile attempts: Linux 7.3.8 does not list Rust entry
points in `available_filter_functions`; kprobe registration explicitly
refuses `rntfs_bulk_prepare` as a notrace function. No profiling result is
claimed from these failed controls. The dedicated instrumented guest module
will be handled separately from this checked stage.
