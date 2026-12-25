# Mixed-tree read workload and partial EOF folios

Independent experimental branch `readmixed` of `rust-ntfs-kernel-readparse`.
Previous read-only optimization summary: [READ-RESULTS.md](READ-RESULTS.md),
base `b675179`, previous module SHA256
`9c8b4b65b4988ebb0e47aa99608df49d8f637420a1eee229eedea7098378dd26`.
New actual source commit: `43905cb`, built module SHA256
`b6282a72585d88cae2f240511441d670600a24a2ba06b4781f2f00a15d341db5`.
No changes to the main checkout/branch, proprietary drivers, or host mounts.
The baseline binary is preserved as ignored `tmp/readmixed-baseline.ko`.

## Workload
Create one regular, synthetic 192 MiB NTFS image with native ntfs3 in a
private QEMU guest. Sixteen nested directories in four projects, 768 files
of sizes 0, 192, 700, 3901, 5123, 16384, 49157, 131089, 524311 and 1048593
bytes, totaling 26,552,048 visible bytes, with deterministic distinct
contents and mixed ASCII/Cyrillic names. The workload is not a trace of a
particular real application. Each workload opens the group, enumerates
and validates the exact name set, stats every file, and optionally opens
each file to stream all bytes in 64 KiB reads (with explicit EOF check)
or to read one 4 KiB aligned region / entire smaller file in a permuted
order. Total mixed-random bytes are 1,744,960. Every timed repetition checks
counts, per-page endpoints and deterministic sums; separate untimed
validation checks every byte of every file and mmap's final partial-page
tail. Every image SHA256 is checked before/after. Modes run with one and
four worker threads for identical work, cold guest VFS/block cache after
`drop_caches=3`, immediately repeated warm. This is not a guarantee of
identical physical disk/device caches, particularly native private inode
state, and TCG virtual disk performance is not desktop hardware throughput.

Same Arch 7.3.8-arch1-1 QEMU TCG 2vCPU/768 MiB; host affinity 6-7 for these
tests. Old/new/native in one guest, module unloaded after clean unmount,
six rotations per boot, three independent boots. Function tracing is
separate from timings. 648 valid timing rows (18 repetitions per cell),
plus earlier exploratory 96-row baseline. Raw logs and aggregation:
`evidence/readmixed/compare-{1,2,3}-guest.txt`, `summary.txt`; use
`python scripts/readmixed-report.py evidence/readmixed/compare-*-guest.txt`.

| workload | cache | threads | old ms | new ms | kernel ntfs3 ms | native/new |
|---|---|---:|---:|---:|---:|---:|
| tree/stat | cold | 1 | 35.264 | 35.898 | 66.482 | 1.852 |
| tree/stat | cold | 4 | 26.205 | 26.627 | 26.873 | 1.009 |
| tree/stat | warm | 1 | 5.663 | 5.782 | 5.908 | 1.022 |
| tree/stat | warm | 4 | 5.925 | 5.969 | 6.424 | 1.076 |
| stream all | cold | 1 | 237.738 | 212.936 | 211.065 | 0.991 |
| stream all | cold | 4 | 146.184 | 131.476 | 135.810 | 1.033 |
| stream all | warm | 1 | 21.044 | 20.895 | 21.680 | 1.038 |
| stream all | warm | 4 | 23.298 | 23.514 | 23.119 | 0.983 |
| random mixed | cold | 1 | 190.139 | 169.014 | 160.757 | 0.951 |
| random mixed | cold | 4 | 112.453 | 101.362 | 96.537 | 0.952 |
| random mixed | warm | 1 | 12.273 | 12.087 | 12.162 | 1.006 |
| random mixed | warm | 4 | 14.314 | 14.274 | 13.898 | 0.974 |

All three boots showed cold stream and random gains over previous custom
module (1.091–1.145×); warm and metadata-only results mostly near parity,
not a blanket win. Cold stream 1t remains roughly native parity and
4t is 3.3% ahead; cold random mixed remains ~5% slower than native. Cold
stream read sectors (512-byte accounting units): old 56,136/56,168
vs new 54,008/54,040, native 54,544 (1t/4t). Random mixed old 7508 vs new
6164, native 5908. Warm zero device sectors for every cell. Metadata-only
native retained private cache for concurrent cold runs: 272 vs around
1960 sectors in new; do not claim identical cold physical cache states.

## Bottleneck and change
Guest traced full-stream 1t: baseline `rntfs_readahead` 120.8 ms
(728 calls), 640 synchronous fallback folios including 480 partial EOF
files, as compared to native's roughly 15 ms readahead. Candidate
`rntfs_readahead` 15.2 ms, actual 480 EOF BIO completions, 160 remaining
synchronous resident folios. Traced inclusive times overlap and aren't a
sum; no trace hooks active for measured repetitions.

New readonly-only mapping helper authorizes a partial end-of-file folio
only for nonresident, uncompressed files whose initialized extent equals
the file size. The complete logical-block-rounded I/O must fit within
one checked physical run and volume/device bounds; no sparse or
uninitialized extent, no mutable mapping. C also verifies VFS i_size
against returned valid length, block alignment, folio bounds and overflow.
Allocation/BIO construction failures use the unchanged checked reader.
Completion strips all invalid bytes, including any transferred final
sector padding, while the folio is still locked and not uptodate; only
success marks it uptodate. No parser/inode/superblock pointer retained
across BIO completion, RCU protects the post-unlock callback tail. No
change to write, journal, compression, sparse fallback or mutable mounts.

## Verification
- 109 host parser tests passed, zero failed, two ignored external fixtures;
  overflow checks enabled. New unit test checks 512/4096 alignment,
  empty/full/non-aligned lengths, initialized, compressed, resident,
  sparse, beyond run/volume refusals.
- Eight final separately booted actual EOF cases: both 512-byte and
  4096-byte logical sectors, each native reference, ordinary Rust,
  one-shot QEMU read EIO (retry exact), permanent EIO (pread fails and
  mmap SIGBUS). New synthetic 5123-byte file's allocated padding
  contains a known nonzero marker; native and Rust expose exact valid
  bytes and zero all 3069 bytes past EOF in the mapped final page.
  Cold mmap independently checked via mincore after DONTNEED. Actual
  EOF callback observed with guest-only function profiler. Every SHA
  unchanged and kernel module cleanly unloaded. No native Windows test.
- Actual normal RO smoke, readstress including MFT/data fault and clean
  unload, 4096-byte logical sector native comparison and existing RW
  refusal, attribute list and compressed read tests all passed.
- Additional one-boot ordinary standard 60 timing rows and parallel 96
  rows repeated successfully; image SHA unchanged and exact contents.
  Cold 64 MiB seq 47.028 ms vs 86.950 native, parallel 1/2/4 workers
  43.590/40.463/45.676 vs 86.563/81.785/89.812; same read sectors in
  each parallel case. Random4KiB slightly native-favored at 1/2 workers,
  4 worker cold near parity. Previous stronger three-boot standard and
  parallel evidence remains in READ-RESULTS.md.
- Exact raw evidence in `evidence/readmixed`. The two independent
  previous READ-RESULTS and READMIXED test suites do not demonstrate
  Windows interoperability for arbitrary write operations or production
  readiness. Never load the prototype into the host or mount actual data.

Reproduce with `RNTFS_CPUSET=6-7 python scripts/readmixed-bench.py --compare`
after preparing baseline module from `b675179` as private
`tmp/readmixed-baseline.ko`. For focused tests:
`RNTFS_CPUSET=6-7 python scripts/readtail-test.py --sector 512` and
`--sector 4096`. The harness restricts nonstandard sectors to explicit
RO test cases and existing geometry suites. Both new test programs guard
PID1 and execute in QEMU only.
