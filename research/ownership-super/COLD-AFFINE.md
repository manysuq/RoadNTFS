# Eager verification with bounded read-ahead and exact extent proofs

The strict cold profile still checks every one of the 4,096 selected 4 KiB DATA pages and the ordered whole-file witness. Pre-submit consecutive native backing blocks in bounded windows through the coherent buffer cache rather than reading one sector-range at a time. The mapping verifier separately proves every interval as an exact affine match to the selected owner; it never substitutes a sample for full visiting coverage. Unsupported mappings keep failing closed. No durable protocol, on-disk write count or journal ordering changes.

Six fresh alternating ordinary QEMU/TCG trials, 16 × (2 × 4 KiB discontiguous pages + fsync), final close/unmount included:

| Median of three fresh guests | RoadNTFS S | stock ntfs3 |
|---|---:|---:|
| Cold mount+open | 419.4 ms | 48.7 ms |
| Cold mount+open reads | 33,320 sectors | 448 sectors |
| Warm pwrite+fsync | 58.4 ms | 39.6 ms |
| Warm through final native drain | 92.8 ms | 52.4 ms |
| Writes through final drain | 304 KiB | 256 KiB |
| Flushes through final drain | 38 | 17 |
| Cold mount through final drain | 512.1 ms | 106.6 ms |

Median **paired** warm ratio 2.08× longer (2.32, 2.08, 1.77); mount-to-drain 4.56× longer (6.35, 4.56, 4.43). A separate earlier base-branch cohort measured 1,063 ms Road cold vs 60 ms native, and 8.88× paired end-to-end. Absolute timings are noisy; neither the lower Road absolute warm timing nor comparisons between separate cohorts prove a warm speedup. Sector counts are unchanged. This branch is not a low-I/O mount: the mandatory full 16 MiB content read remains. [All raw measurements](cold-affine-paired-results.json). Reproduce with the existing super_bench.py, super_cycles.py and range codec tests.
