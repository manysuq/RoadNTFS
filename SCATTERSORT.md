# Independent physical submission ordering experiment

Base: `e6198ff` optional bounded raw32/64/128 scatter implementation.
Code-only experiment `cdf5af1` reuses the already computed physical buffer
lock order for submission of marker-free raw buffered blocks. Original
slot-to-buffer/source association, full validation and wait for every buffer
remain unchanged. Adjacent physical raw data may therefore merge more easily
in the block layer; there is no ordering or durability promise inside an
unsynced raw batch. Journal and ordinary synchronous paths retain their
original order. Default raw capacity remains 32, no new option.

Actual expanded test suite includes every prior 22 64/128 scenario plus a
native-created fragmented file with 96 permuted logical blocks across two
physical runlist extents, exact whole-image and independent ntfscat proof for
each capacity. It uses only fresh synthetic regular images in QEMU; never
mount or load either module on the host. Existing default32 and strict deferred
suites also run to catch shared submission-path regressions.

`RNTFS_CPUSET=6-7 python scripts/scattersort-bench.py` compares the exact
prior unsorted module `e6198ff` and sorted experiment at each of 32/64/128
slots plus stock ntfs3 in one QEMU guest with identical initial files. The
modules have the same name and are loaded/unloaded sequentially in the guest
outside timed I/O. Seven rotated repeats put each driver in every order
position once; all nine workloads retain their durable pwrite+final-fsync
semantics and independent raw/data oracles. No selective benchmark omission.
The report script retains every sample. Performance results are not claimed
until benchmark completion.

## Observed results

All 24 actual expanded raw cases, default32 raw and strict deferred suites
passed, including the native-created two-run fragmented file and exact data/
raw oracle. All three paired benchmark guests passed whole-image/payload checks;
1,323 complete samples are retained under `evidence/scattersort`.

Physical sorting has a repeatable, workload-dependent benefit: at 128 slots,
window-random 4K writes improved 15.605→11.610 ms (1.34x; paired boot ratios
1.57x/1.29x/1.30x), and 512 unique random 4K writes 25.279→22.402 ms (1.13x;
1.10x/1.20x/1.12x per boot). The 64-slot window-random case is 1.37x faster,
32 slots 1.21x faster. Other medians are mixed or close, and 128-slot short
sequential was slower in two boots. O_DSYNC is not changed by this patch at
all, and its varying medians (including 0.78x at 128 in the all-sample table)
indicate concurrent-host timing noise; no speedup is attributed there.
Recommend the generic raw physical locality improvement, not a claim that
all workloads improved or that it beats native on every workload. The exact
paired evidence includes losses as well as gains; no benchmark-specific code
paths or weakened durability semantics were introduced.
