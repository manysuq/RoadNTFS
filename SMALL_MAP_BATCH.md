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

## Final measured comparison (negative elapsed-latency result)

Full matrix: six randomized rounds, all six workloads and three variants
per round (**108/108 independently verified samples**), one identical
source image for each workload cloned fresh per sample. Exact prior
module hash `d51e42a...` vs current opt-in batch build (hash recorded in
result log) vs actual stock **kernel ntfs3**, not ntfs-3g/FUSE. Arch
7.3.8-arch1-1 QEMU default TCG, 2 vCPU/768 MiB pinned to 8–9, raw drive
`cache=none`, 512-byte sectors. Identical warmed original bytes and
statfs, `O_DSYNC` FD and prior syncfs; time only the actual single
pwrite/append/ftruncate, `fsync(fd)`, `syncfs(fd)` in the guest. Source
SHA unchanged. Every sample independently verified actual initialized
size == logical size, same physical allocation amount across all three
writers, correct physical/raw data and allocation owners/bitmaps; all
Rust variants have exactly the same final physical LCN map. Native may
choose different LCNs for new allocation, and has different journal/cache
semantics. No sample removed or selected by timing.

Six-run medians and ranges (ms):

| Workload | Prior serial | Opt-in batch | Native ntfs3 | Batch relative to prior |
|---|---:|---:|---:|---:|
| Append 1 | 36.357 (35.532–36.729) | 37.250 (36.879–37.621) | 7.654 (7.568–7.715) | 2.46% slower, 0/6 faster |
| pwrite 1→2 | 40.419 (39.732–40.904) | 40.724 (40.359–41.985) | 9.307 (9.131–9.651) | 0.75% slower, 0/6 faster |
| Append 2 | 38.727 (38.209–39.975) | 38.759 (38.344–39.761) | 7.510 (7.377–7.868) | 0.08% slower, 3/6 faster |
| pwrite 2→3 | 42.434 (42.007–43.166) | 43.095 (42.742–43.645) | 9.731 (9.369–9.815) | 1.56% slower, 1/6 faster |
| Tail truncate 4→2 | 42.904 (42.451–43.277) | 42.419 (41.422–43.057) | 5.529 (5.408–5.712) | 1.13% faster, 5/6 faster |
| Existing-map overwrite (unchanged control) | 20.684 (19.769–22.190) | 20.189 (19.684–21.072) | 6.178 (6.144–6.328) | 2.40% faster despite no code-path change, 4/6 |

Median completed guest virtual-device write I/Os / 512-byte sectors /
flush I/Os (and median accumulated block-layer flush milliseconds for
both Rust modes):

| Workload | Prior | Batch | Native | Request reduction | Rust flush ms |
|---|---:|---:|---:|---:|---:|
| Append 1 | 25/128/9 | 19/128/9 | 9/48/3 | 24.0% | 16→16 |
| pwrite 1→2 | 32/176/10 | 22/176/10 | 11/64/3 | 31.25% | 18→18 |
| Append 2 | 28/152/9 | 20/152/9 | 9/48/3 | 28.57% | 16→16 |
| pwrite 2→3 | 35/200/10 | 22/200/10 | 11/72/3 | 37.14% | 18→18 |
| Tail truncate 4→2 | 36/208/10 | 21/208/10 | 7/40/2 | 41.67% | 18→18 |
| Overwrite control | 9/32/5 | 9/32/5 | 6/24/3 | 0% | 8→8 |

**Conclusion:** fewer submitted device write requests are real and
repeatable; elapsed speed improvement is not. Most small-map cases are
slightly slower in this guest, even though sectors and barriers are
identical. Tail truncate improves 1.13% median, smaller than the apparent
difference on the unchanged overwrite control, so it is not evidence of
strong general acceleration. Native ntfs3 remains decisively faster
(about 3.27–7.67× versus this batch prototype); the prototype's full old/new
pictures and many required ordered durability barriers dominate. In
particular accumulated device flush time stays ~16–18 ms on the affected
small-map operations. We do **not** make this modifier the default due
to the negative elapsed result; it remains an independently verified
explicit experiment. Device counters are virtual block-layer events, not
parser call counts or NAND writes; accumulated request times may overlap
and are not additive wall-clock phases.

Separate prior/serial/batch/native **24/24 sample** smoke on the same
seed per case confirmed exactly equal default-serial and prior block
counts and matched Rust maps. A single serial append1 sample had a
352.84 ms TCG/host scheduling outlier; it is retained in the smoke CSV.
The 24-sample smoke is not included in the subsequently planned six-round
matrix; the latter was not filtered. The earlier 12-sample baseline was
also kept separately and is not mixed into final statistics.

Reproduce using `RNTFS_CPUSET=8-9 python3 -u scripts/small-write-bench.py
--rounds 6 --baseline-sha <actual prior module hash>` with the exact prior
module saved in local `tmp/small-batch-baseline.ko`, and an unused CSV
output name. Full samples in `results/small-write-compare.csv` and
`.txt`; separate four-variant smoke `results/small-write-compare-smoke.*`.

Fresh final legacy **large** ordered batch smoke re-run on this exact
module after the matched benchmark: all eight earlier bulk/promotion/
large-map lifecycle actual workloads pass native/raw proof, exit zero.
No regression found in the pre-existing larger operation support. See
`results/small-batch-legacy-large-smoke.txt`.
