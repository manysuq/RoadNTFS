# Optional grouped nonresident ordinary same-size DATA submission

Independent experimental kernel prototype branch from verified `0dba18d`.
No change to the default serial mode, private journal format, existing
allocation batch option, file support limits, initialization or recovery.
No host module load, host mount, user volume, or public branch was
modified. This is **not** a production NTFS driver or native NTFS $LogFile.

## Baseline and rationale

The exact previous module was preserved in
`tmp/fragment-write-baseline.ko` (SHA-256 recorded in
`results/fragment-write-local-binaries.sha256`). Two preliminary actual
QEMU measurements per physical layout showed increasing elapsed time with
more independently allocated runs for the same fully initialized 128 KiB
ordinary file. All eight results were independently verified.

| Physical runs | First durable pwrite, median ms | Repeat warm, median ms | Write I/O requests |
|---:|---:|---:|---:|
| 1 | 29.172 | 11.000 | 9 |
| 4 | 31.370 | 11.908 | 12 |
| 16 | 33.004 | 12.491 | 24 |
| 32 | 34.579 | 13.503 | 40 |

Every timed Rust transaction submitted 528 512-byte sectors and 5
completed guest flush requests, including the user durability calls.
The first write includes the ordinary per-inode mapping ownership proof;
repeat write uses the existing verified per-inode mapping. Physical
fragmentation is not an excuse to weaken that proof.

The independent modifier `experimental_journal,experimental_batch_data`
only changes *submission within the existing DATA target phase*. Each
target is a distinct, already validated aligned physical block. Capture
the exact same old payload, flush it before publishing PREPARED, publish
and flush PREPARED, submit the same complete target images in one bounded
(up to 32 targets) existing kernel block-plug batch, wait every completion,
flush the target phase, and publish/flush CLEAN. No on-disk fields,
checksums, state transitions or barriers changed. Contiguous plans retain
the original run path, even with the modifier enabled. The pre-existing
buffer-head batch checks bounds and uniqueness, takes refs and locks all
buffers in sorted order before copying, preserves plan-to-buffer logical
association, and waits all completions including errors. Any failure
leaves the existing error latch and pending recovery rules unchanged.
The modifier does not enable writes, is rejected for RO/unjournaled use,
and cannot reconfigure a live mount. It does not enable the separate
metadata phase-batching option.

## Verified correctness

Fresh checked-overflow standalone Rust suite: **119 passed, 0 failed,
2 existing ignored**. Three new independent DATA group tests compare
the exact durable complete image and all four journal durability
barriers against the original serial path for contiguous/fragmented
1/4/8/32 block maps; exhaust 4- and 8-block completion masks, and seven
representative 32-block masks, each with full or torn non-prefix sector
completion in reverse logical order (558 scenarios); and model
before/after/torn failure at every ordinary protocol step for the
32-block case. Recovery remains the original serial implementation.

Actual QEMU tests on independently prepared native NTFS images with
4 and 32 physical runs: **12 selected sector write failures** (old-log
payload, PREPARED header, three separate target groups, CLEAN publication)
and abrupt QEMU cuts following actual EIO and latched write failure. For
each, independent parsing checked exact old log payload, physical
target plan, old and new checksums and whole-image contents outside
the allowed journal and target ranges. Normal serial journal mount
restores the original entire nonjournal image. Two additional mixed
sector histories deliberately interrupt the original serial rollback and
subsequently recover exactly. Two old payload checksum corruptions
are rejected with full image SHA unchanged. New option guards exercise
no-journal, old unlogged writer, read-only and valued-flag refusals, the
pre-existing reserved-journal no-bypass guard, and the original explicit
serial mount. Exact image SHA remains unchanged. Native stock kernel
ntfs3 re-mounts and verifies data independently after each recovery.

A real 32-run file received four distinct unaligned O_SYNC ordinary
writes including single-block, crossing run boundaries and EOF-adjacent
RMW. Each full readback passed, followed by fsync/syncfs, zero-length
write unchanged, fresh stock native read, independent ntfscat, exact
whole-volume nonjournal picture, unchanged mapping and native bitmap,
and `ntfsfix -n`. Correctness does **not** establish Windows crash
journal compatibility or support for arbitrary NTFS geometries. Only
private disposable regular-file images were attached to QEMU.

## Measured status (preliminary, no final speed claim)

One actual matched smoke round, sixteen independently verified samples:
prior exact module, current serial, current opt-in group, actual stock
**kernel ntfs3**, four physical layouts. The current serial path and
contiguous control behaved consistently. Repeat warm latency in 16 and
32-run cases showed preliminary potential, not a statistically grounded
result (4-run group sample was affected by concurrent correctness-test
load; kept rather than excluded). The native driver still wins in these
preliminary cases. Every result is retained; these are not the completed
six-round measurements. No default is enabled based on these timings.

The planned six randomized matched rounds (72 samples, each first and
repeat measurement) were deliberately stopped while the PC owner began
gaming. Only two preliminary rows had been written. They are retained
separately as `tmp/fragment-write-compare-paused-while-gaming.csv` and
the corresponding log and are **not included** in the final statistics.
No test process remains running. Resume when the PC is not busy with a
fresh full matrix rather than mixing load conditions.

## Reproduction and artifacts

Arch guest kernel 7.3.8-arch1-1, default QEMU TCG 2 vCPU/768 MiB,
CPU affinity 8–9, raw drive `cache=none`, 512-byte sectors. Same seed
cloned for every variant/case in a run; stock native source generated
once and copied to private regular-file images. Fragmented layouts
are generated by independently relocating only proven-free allocation
clusters, retaining data/mapping/header and native bitmap semantics with
backward and forward LCN deltas. Every physical layout is independently
validated by native `ntfscat`/`ntfsfix -n` and a raw ownership oracle.
Each timed write uses O_DSYNC, followed by fsync and syncfs; first
and repeat on the same FD require exact logical/allocated/initialized
size, matching final data, unchanged LCN map and bitmap; for Rust,
all non-journal/non-target bytes must remain identical. The previous
and optimized modes use the same private undo guarantees. Native ntfs3
uses different journal semantics and should not be claimed to offer
the same custom data-undo guarantee. This is a guest workload result,
not host throughput, not real-device production safety.

```sh
RNTFS_CPUSET=8-9 taskset -c 8-9 python3 -u scripts/fragment-write-fault-test.py
RNTFS_CPUSET=8-9 taskset -c 8-9 python3 -u scripts/fragment-write-bench.py \
  --rounds 6 --variants prior grouped native \
  --baseline-sha b15cf2e2a14e9818bdb492664b4d871e803d57f4d81990b9c1ca08d8ac1e74ff
```

See `results/fragment-write-baseline.{csv,txt}`,
`results/fragment-write-compare-smoke.{csv,txt}`,
`results/fragment-write-model-tests.txt`,
`results/fragment-write-fault-checks.txt`, and
`results/fragment-write-local-binaries.sha256`. Complete guest logs
remain in `tmp/`; ready baseline/module/model binaries are preserved.
The scripts refuse unsafe argument combinations, run rootless on the
host and require at least 10 GiB free disk space. Do not mount the
prototype on a real volume.

## Final six-round matched comparison (completed after gaming)

A new full randomized matrix was completed after the machine settled
(99–100% idle at start, ~13 GiB available memory, ≥65 GiB available disk).
All **72/72 independent sample checks passed**. Each of the six rounds
includes every physical layout and all three implementations in
random order. The earlier paused and smoke measurements are excluded.
No sample was removed based on time. No concurrent local heavy work
was done during this matrix. Prior module b15cf2e2…, current experimental
group module ac38bb6f…, exact kernel image hash bd29bdc2…; full hashes
in results and binary manifest. These are elapsed medians and ranges in
milliseconds, with paired group wins in each set of six repetitions.

| Runs | Phase | Prior median (range) | Opt-in group median (range) | Native ntfs3 median (range) | Relative elapsed change; wins |
|---:|:---|---:|---:|---:|---:|
| 1 | First | 28.408 (27.881–30.039) | 29.579 (27.936–30.052) | 6.636 (6.508–6.768) | 4.12% slower; 2/6 |
| 1 | Repeat | 11.070 (10.591–11.537) | 11.003 (10.687–11.136) | 3.578 (3.499–3.776) | 0.61% faster; 3/6 |
| 4 | First | 30.864 (29.309–34.104) | 31.235 (29.812–32.489) | 7.037 (6.857–7.557) | 1.20% slower; 4/6 |
| 4 | Repeat | 11.795 (11.218–17.593) | 11.407 (11.181–12.073) | 3.768 (3.559–3.949) | 3.29% faster; 4/6 |
| 16 | First | 33.139 (31.903–33.966) | 31.781 (31.126–32.047) | 7.525 (7.278–7.814) | 4.10% faster; 6/6 |
| 16 | Repeat | 12.773 (12.519–13.434) | 11.540 (11.129–12.063) | 4.063 (3.920–4.681) | 9.65% faster; 6/6 |
| 32 | First | 33.743 (32.784–34.451) | 33.029 (32.258–33.614) | 7.660 (7.546–9.536) | 2.11% faster; 4/6 |
| 32 | Repeat | 14.030 (13.515–15.646) | 11.795 (11.332–13.032) | 4.550 (4.244–4.822) | 15.93% faster; 6/6 |

For the repeated 16- and 32-run workloads, the old and new ranges do
not overlap: a meaningful elapsed improvement in this specific guest
workload. The one contiguous run is an unchanged target-path control,
and shows that first-write variation is several percent even without
a target grouping change. The 4-run case is inconclusive, and smaller
first-write effects should not be overinterpreted. The native driver
still takes substantially less time in every tested case.

Every Rust variant submitted the **same** completed guest block I/O
counts, despite lower elapsed time at high fragmentation. First reads
are 32 completed requests in every Rust layout; warm reads are zero.
Writes / 512-byte sectors / completed flushes are respectively:

| Runs | Both Rust modes | Native ntfs3 |
|---:|---:|---:|
| 1 | 9/528/5 | 6/272/3 |
| 4 | 12/528/5 | 9/272/3 |
| 16 | 24/528/5 | 21/272/3 |
| 32 | 40/528/5 | 37/272/3 |

This is a concurrency benefit from overlapping target completion waits,
not a reduction in bytes or barriers. Summed device request latencies
may increase because independent requests overlap (e.g. 32-run repeated
write accumulated write I/O time median 11→18.5 ms), while elapsed
duration decreases; that statistic is not the wall time. The grouped
mode retains the same private undo proof and is still **explicit
opt-in**, with no general speed/production claim. The first-write
32 physical reads appear to be a separate measurable opportunity:
a future experiment may group the exact old-image capture using coherent
buffer heads while requiring all reads to succeed before PREPARED. No
such read-side change is included here.

Full final results: `results/fragment-write-compare.csv`,
`results/fragment-write-compare.txt`; raw guest logs and ready binary
snapshots remain in `tmp/`. Earlier smoke and paused records remain
separate. No host mount, user disk, or unrelated branch changes.
