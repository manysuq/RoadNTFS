# Completion wave without phase timing probes

A reproducible isolated S experiment based on #51. `build.py` removes the
phase instrumentation and extent transport's elapsed-time counters without
altering the DATA completion wave, owner checks, or fence ordering. The
mode selection still defaults to the old transport. No production source
exporter, real media, host-module loading, or interruption test is involved.

Two actual native 16-MiB nonresident fragmented files, each with a native
8-MiB fragmented reserve: the layouts use different allocation sequences,
three target runs and two reserve runs. Shape 0 puts their FILEs in one
4-KiB MFT group; shape 1 puts them in separate groups. Every mode of each
layout starts from identical bytes, including common allocations and the
dormant comparison arena; no F setup is needed in this S/stock matrix.
The guest executable is the same in all three modes. S8 and S8wave are
the exact same ordinary module with extent_submit disabled or enabled.
No added timers in these kernel paths. Guest time measurements distinguish
mount/open, pwrite, fsync, and ordinary close/unmount; no host CPU claims.

| Native layout / workload | Mode | Warm total ms | Sum fsync ms | Mount/open ms | Write KiB / flushes |
|---|---|---:|---:|---:|---:|
| 0 / once | S8 | 341.50 | 182.92 | 332.99 | 16444 / 10 |
| | S8wave | 317.76 | 133.84 | 342.26 | 16444 / 10 |
| | ntfs3 | 172.77 | 34.67 | 43.37 | 16392 / 2 |
| 0 / per MiB | S8 | 620.26 | 206.58 | 347.88 | 16556 / 38 |
| | S8wave | 362.56 | 202.01 | 374.01 | 16556 / 38 |
| | ntfs3 | 204.46 | 71.18 | 43.22 | 16512 / 17 |
| 1 / once | S8 | 367.98 | 190.94 | 339.84 | 16448 / 10 |
| | S8wave | 429.43 | 175.34 | 374.54 | 16448 / 10 |
| | ntfs3 | 233.92 | 34.33 | 39.73 | 16392 / 2 |
| 1 / per MiB | S8 | 459.78 | 219.54 | 422.57 | 16560 / 38 |
| | S8wave | 303.28 | 160.60 | 323.22 | 16560 / 38 |
| | ntfs3 | 231.61 | 65.76 | 44.87 | 16512 / 17 |

Three rotated orders per table group, 36 timed ordinary guest runs total,
4608 pwrites and 306 fsync calls. Each verified both native exact runlists,
full DATA and old reserve DATA, native and live mtime/ctime, other SI fields,
allocation bitmap, and all four fragmented anchor/alias bystanders.
Eight independent stock ntfs3 read-only full readbacks and four clean
RoadNTFS (default reader interoperability) reopens checked content and
timestamps after actual publication; the entire 128-MiB image was
byte-for-byte unchanged after each clean no-edit RoadNTFS cycle.

The wave was faster in **11/12 paired fsync sums**, including all six
one-fsync trials. For the one-fsync profiles, paired S8wave / S8 warm
ratios were 1.471, 0.851, 0.882 (shape 0) and 1.043, 1.167, 1.104 (shape 1).
For per-MiB profiles, warm ratios were 0.518, 0.546, 0.972 (shape 0)
and 0.399, 0.660, 0.949 (shape 1); a substantial part of this apparent
gain comes from noisy pwrite elapsed, despite the identical pre-fsync
path. Do not equate transport attribution with robust end-to-end
throughput. No dropped DATA or reduced fencing: writes and flushes match
within every pair. The opt-in wave still has separate, bounded memory
overhead. Stock ntfs3 is faster overall on the median of each profile.

The strict whole-target checksum and native admission still dominate
cold mount/open (~323–423 ms versus stock ~40–45 ms by profile medians).
Consider improving the required reads themselves rather than weakening
verification or making claims from noisy pwrite comparisons. The
separate `restore.py` experiment retains reference checksums and final
digest; its performance is a separate measurement, not assumed here.

[Complete ordinary matrix](matched-ordinary.json).

    python3 research/s-ordinary-wave/build.py --out /absolute/new/build/s-ordinary
    make -C "$RK_SWAP_MODULES/build" M=/absolute/new/build/s-ordinary RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" modules
    python3 research/s-wide-epoch/matrix.py --s-module /absolute/new/build/s-ordinary/rust_ntfs.ko --ordinary-wave --fragment-profile 1
    python3 research/s-wide-epoch/matrix.py --s-module /absolute/new/build/s-ordinary/rust_ntfs.ko --ordinary-wave --fragment-profile 0 --same-mft-group

Ordinary wave source and module hash are recorded with every matrix.
No power-loss qualification is inferred.

## Cold exact checksum transport: no robust speedup

The separate opt-in `restore.py` candidate retains the same native audit,
all mandatory per-page checksums, and the complete logical digest in the
original on-volume grammar. After native owner validation and before
exposing the mount, it acquires a bounded set of 256 exact coherent block
buffer refs, validates offsets/bounds/geometry, issues the kernel
`bh_read_batch`, drains every completion, verifies success/cleanliness
and calculates CRC directly from each pinned buffer. No speculative
neighbour reads, duplicate per-page buffer lookup, intermediate scratch
copy or shortening of validation. The original verifier is still the
default, independent of the write wave. Allocation is a temporary
256-pointer heap workspace, not a second file-sized data buffer.

Same-binary comparison S8wave versus S8read (both already have the DATA
completion wave), and stock, with fresh identical byte images within each
layout. Three rotated orders, 16 MiB / one fsync. All 18 ordinary timed
cycles verified the full native target, reserve, runlists, SI, allocation
bitmap and bystanders. Four independent stock full readbacks plus two
actual S8read clean reopen cycles passed. The mount proof logged exactly
4096 checksummed pages when the candidate was selected, including the
post-write no-edit clean rereads; the complete images stayed unchanged
after those clean reopens. In particular this is not just a generation-zero
benchmark: both clean reopens verified the final selected vector of
the published nonzero generation.

| Layout | Mode | Mount/open median ms | Cold total ms | Warm total ms | Mount read sectors |
|---|---|---:|---:|---:|---:|
| 0 | S8wave | 331.21 | 615.61 | 284.40 | 33360 |
| | S8read | 322.87 | 672.75 | 349.88 | 33360 |
| | stock | 37.16 | 299.64 | 256.67 | 448 |
| 1 | S8wave | 382.23 | 682.36 | 323.46 | 33368 |
| | S8read | 355.00 | 705.70 | 335.09 | 33368 |
| | stock | 45.18 | 223.53 | 177.00 | 448 |

Paired mount/open S8read / S8wave ratios 0.976, 1.006, 0.919
(layout 0); 0.766, 1.204, 0.929 (layout 1).
No reduction in necessary read bytes; no reproducible major mount
speedup and no improved full elapsed median. Keep this isolated,
disabled-by-default result as a negative finding. Do not spend more
time tuning this same window based on these medians. A fundamentally
different end-to-end cold verification transport could be studied, but
a lazy or omitted checksum would change the present contract. The
warm write-wave's established fsync benefit is not a license to
claim overall parity. No power-loss qualification, arbitrary-device
or shipping guarantee.

[Matched cold experiment](matched-restore.json), 2304 pwrite and
18 fsync calls in addition to the 36 ordinary wave runs above.

    python3 research/s-ordinary-wave/restore.py --out /absolute/new/build/s-restore
    make -C "$RK_SWAP_MODULES/build" M=/absolute/new/build/s-restore RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" modules
    python3 research/s-wide-epoch/matrix.py --s-module /absolute/new/build/s-restore/rust_ntfs.ko --ordinary-wave --restore-compare --fragment-profile 1
    python3 research/s-wide-epoch/matrix.py --s-module /absolute/new/build/s-restore/rust_ntfs.ko --ordinary-wave --restore-compare --fragment-profile 0 --same-mft-group
