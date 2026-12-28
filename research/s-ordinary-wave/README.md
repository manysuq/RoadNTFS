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

Ordinary waveform source and module hash are recorded with every matrix.
No power-loss qualification is inferred.
