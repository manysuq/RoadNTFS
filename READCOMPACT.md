# Compact immutable readonly metadata caches

Base 4b5f5a6. Actual private QEMU profile (tracefs/function profiler and guest /proc/slabinfo) on a fresh native-created 64MiB NTFS image containing 6000 40-byte files. Cold stat populated 5996 extra 4KiB and 6000 extra 1KiB `kmalloc` active objects in baseline; native ntfs3 did not allocate a 4KiB object per file. Profiling times are instrumented and not used as speed claims.

Only immutable checked-record lookup now starts with one-run state and allocates an exact resident payload capacity (minimum one byte), rather than reserving 32 runs and 4KiB for every file. Fragmented maps retry 4,32,256,1024,4096 entries; existing >32-run mount budget unchanged. Attribute-list fallback reconstructs full independent scratch/output buffers. Mutable path still starts at 32 runs and uses full 4KiB resident storage. Rust verifies explicit capacity before copying and cached read borrows only actual initialized resident length; exact and undersized buffer canary test exercises the FFI on every checked resident fixture record. No skipped NTFS checks.

Actual active kmalloc-byte delta after 6000 stat: baseline 31,504,384; compact 1,724,160 (94.5% drop, 18.3x lower); ntfs3 in compact guest 6,197,248. This is measured allocator active-object bytes, not total system RAM, and excludes separate inode/pagecache allocations. Compact profile has zero additional 4KiB and 1KiB objects; all data checks and entire image SHA verified.

Untraced matched 3 same-guest boots, six balanced rotations per boot, baseline/compact/native stock, 432 samples. Medians ms (baseline / compact / native):

| Workload | Cold | Warm |
|---|---:|---:|
| list1200x3 | 30.128 / 29.977 / 74.065 | 7.793 / 7.695 / 13.264 |
| stat1200 | 39.117 / 35.340 / 60.032 | 6.673 / 6.684 / 5.747 |
| small1200 | 89.186 / 85.436 / 128.327 | 11.304 / 11.335 / 10.396 |
| mixed list/stat4800 | 350.503 / 341.572 / 369.113 | 43.139 / 43.216 / 41.939 |

Cold stat improved 1.09–1.12x in each boot; cold small reads 1.018–1.099x. Warm latency mostly flat, native warm stat/read still faster. Every content/name/count check and raw SHA unchanged. The invalid extra uppercase probe on stock default case-sensitive mount in an initial harness attempt was removed only for native (ordinary timed workloads unchanged), and all three full runs repeated.

Regular host parser suite and readonly VM smoke: 108 passed, 2 ignored external-fixture tests, 0 failures; exact resident-copy FFI check passed in actual fixture. See broad regression evidence separately.
