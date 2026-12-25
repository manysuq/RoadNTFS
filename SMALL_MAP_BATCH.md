# Explicit ordered batching for ordinary small mapped file operations

Independent local branch from verified kernel prototype `d3d483a`; same
experimental journal format and default serial path, no new on-disk
operation IDs, no modification to any other branch or user volume. The
existing modifier `experimental_batch_alloc,experimental_journal` now
also selects grouped I/O for the eight previously serial small-map
metadata kinds. It still cannot enable writes by itself. Existing plain
same-size nonresident overwrite and larger allocation transaction
families are unchanged by this change.

## Measured baseline and rationale

The prior exact module (`d51e42a...`) was preserved in
`tmp/small-batch-baseline.ko`, and tested before changing the implementation
on six ordinary workloads, two runs per case. Prior medians of total
operation + fsync + syncfs, write I/Os / 512-byte sectors / flush I/Os:

| Workload | Prior median ms | Prior block counts |
|---|---:|---:|
| Append 300 B inside one allocation cluster | 36.908 | 25 / 128 / 9 |
| Full 5000 B pwrite, 1→2 clusters | 42.057 | 32 / 176 / 10 |
| Append 1024 B inside 2 clusters | 39.758 | 28 / 152 / 9 |
| Full 9000 B pwrite, 2→3 clusters | 44.233 | 35 / 200 / 10 |
| ftruncate 4→2 clusters to 4417 B | 44.174 | 36 / 208 / 10 |
| Existing-map 4096 B overwrite (control) | 22.052 | 9 / 32 / 5 |

These are preliminary baseline measurements, not matched final A/B
statistics. All 12 outputs passed independent initialized-size, data,
runlist, ownership and volume-bitmap checks and native remount. The main
observed avoidable submission overhead is the many individual metadata
old/new picture writes and multiple target calls inside each existing
independently durable phase. The large-map allocation path already had
proved ordered batching. The change applies that model to small maps;
there is no change to whether or when durability barriers occur.

## Exact unchanged phases

| Kind | Live ordered target groups (durability flush between groups) |
|---|---|
| 7, 19, 21 | DATA initialization; native bitmap reservation; FILE + parent |
| 12, 20 | existing allocated DATA update; FILE + parent |
| 13, 29 | retire old FILE mapping + parent; release native bitmap |
| 30 | retained initialized DATA; FILE + parent; release native bitmap |

Every kind preserves the complete checksummed old/new payload images,
flush-before-PREPARED, durable dirty flag before any target write, same
group-boundary flushes, COMMITTED publication, durable dirty-clear and
CLEAN. The opt-in submits old and new pictures in two contiguous runs,
then submits multiple target blocks *only within* one pre-existing phase.
All completions are waited for. For releases, unchanged DATA pictures are
immutable witnesses and never written in live apply or undo. Failure may
leave any subset of current group's old/new sectors; exact old-overlay
preflight and subsequent serial recovery remain unchanged. No writes
acknowledged ahead of existing private journal commit.

C allocations are made before IO, and the eight Rust commit FFI paths
validate exactly one 4 KiB scratch block (serial) or `(count+1)*4096`
with count4..8, at most **36 KiB** (opt-in), before creating a Rust slice.
All preflight and cache refresh use the same first 4 KiB scratch. No
extra arbitrary stack allocation, expanded planner cap, new operation
IDs, altered write verification or host mount/system changes. Metadata
journal on-disk pictures and serial recovery compatibility unchanged.
The default serial path retains its old ordered target loop, old/new
payload writes and all safety checks.

## Actual verification

`RNTFS_CPUSET=8-9 python3 scripts/small-batch-phase-test.py` uses only
fresh guarded synthetic images, and `scripts/small-write-bench.py` uses
all ordinary pwrite/append/truncate/fsync workload cases on cloned
identical seeds. The latter tests the exact prior module, the current
serial mode, current explicit batch mode and native kernel `ntfs3`.
Every benchmark result is verified via fresh stock ntfs3 remount plus
independent `ntfscat`, raw DATA mapping, initialized size, physical
ownership, exact data and volume bitmap delta. Both paths use the same
user API durability calls; not a claim that native `$LogFile` and this
experimental private undo journal provide identical recovery semantics.

Safety: scripts abort below 10 GiB disk reserve; rootless host, QEMU guest
only, real Data/system untouched. Ready `.ko` and model-test binaries
preserved. These improvements are limited to the supported simple
experimental writer geometry; no production readiness or real-volume
installation claim.

Fresh checked-overflow Rust suite **116 passed, 2 prior ignored**. Actual
full suite exit 0: all eight small-map kind families in thirteen live
smoke workloads, one- and multi-cluster O_TRUNC/reallocate, native remount
and exact full physical/logical bytes. The one-cluster forbidden live
witness sector fault did not prevent successful deletion (witness is
never written). Actual **83 sector-target faults** include old/new payload,
PREPARED publication, each selected durable phase (including both ends of
multi-target groups), and failed COMMITTED publication. Each recovered
exactly through the original serial driver mode. Eight synthetic mixed
old/new sector images also recover the complete old volume exactly; two
corrupt bitmap/owner source images refused SHA-identically. Boundary
2/4-cluster retain and forward/backward growth cases included. The
actual group tests inject through failed COMMITTED publication; post-
COMMITTED CLEAN finalization order was not changed and is covered by the
all-cut models and previous serial guest tests, not claimed as an extra
actual batch post-COMMITTED fault here.

Ready binaries retained locally (`tmp/small-batch-baseline.ko`,
`tmp/small-batch-verified.ko`, `tmp/small-batch-models`) with exact hashes
in `results/small-batch-local-binaries.sha256`. These are **only** for the
explicit disposable guest tests, not loading on the user host. See
`results/small-batch-model-tests.txt`, `results/small-batch-phase-checks.txt`,
`results/small-write-baseline.csv`/`.txt`.
