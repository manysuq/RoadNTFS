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
