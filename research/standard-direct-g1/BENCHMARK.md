# V5 conservative direct g1 vs stock ntfs3: matched synthetic work

Identical actual O_WRONLY|O_DIRECT prepared data, fixed initialized 16MiB target, pwrite then explicit fsync for every request, no read or output inside measured work. Signed kernel 7.3.8, QEMU TCG, fresh disposable regular 128MiB native images and same seed in every pair, counterbalanced order, 3 trials per density/workload. Road exact-shadow V5 uses **four full native proof passes per accepted request/fence**, not the previous Fast Standard buffered writer. Every Road output compared against exact independent full raw image, target/reserve and native control/bitmap/log; stock has ordinary NTFS timestamp and metadata writes, verified unchanged allocated native mapping, native target/reserve/control/bitmap, matching final stat, and physically RO native reopen. Not equal metadata/durability contract: Road fixed DATA-only and extra exact proof, stock ordinary mounted NTFS behavior, no crash cut or hardware. Mount/open and final ordinary drain separate. "Work" excludes mount/drain but includes the first direct request; no data-pagecache warmup.

**24/24 valid rows, 12 paired; stock wins all 12.** Road 2304 accepted checked fsync ACK, 9216 complete native checks, direct parent callbacks drained. Unpaired smoke not scored.

| Workload | Density | Work ms Road/ntfs3 | pwrite total ms Road/ntfs3 | fsync total ms Road/ntfs3 | mount/open ms Road/ntfs3 |
|---|---|---:|---:|---:|---:|
| 16MiB seq 128×128KiB | sparse | 377.82 / 128.67 | 190.50 / 38.60 | 187.12 / 89.75 | 69.63 / 31.27 |
| 1MiB random 256×4KiB | sparse | 734.78 / 150.59 | 359.61 / 47.56 | 374.85 / 102.80 | 72.22 / 30.37 |
| 16MiB seq 128×128KiB | dense | 841.67 / 104.06 | 420.72 / 31.95 | 418.24 / 71.70 | 128.56 / 32.92 |
| 1MiB random 256×4KiB | dense | 1669.44 / 159.43 | 822.45 / 48.65 | 846.78 / 110.59 | 121.77 / 30.42 |

Values are separate medians in ms; do not sum medians as a paired result. Actual per-call pwrite P50 across trials Road/ntfs3 (same order): 1.381/.235, 1.329/.165, 3.174/.212, 3.203/.157 ms. fsync P50: 1.376/.633, 1.397/.442, 3.136/.571, 3.239/.464 ms. Median drain Road/ntfs3: 6.13/5.64, 6.90/5.47, 7.64/5.95, 7.89/5.56 ms. Every Road/stock arm completed the same number of fsyncs and actual work flushes (128 or 256); stock may additionally flush on unmount. Physical write sectors differ because stock supports native metadata changes. All per-call observations, sector/flush counts, source hashes and pairwise ratio data retained in `bench-results.json`. This is a conservative qualification baseline, not a useful fast-mode score. Native metadata-proof cost scales with density; an independent diagnostic build will measure its actual share and distinguish iomap and checked flush before changing architecture.

Durable raw evidence archive `direct-g1-v5-bench-evidence.tar.zst`: SHA-256 `b98cf5d89e7c86d19e41893a014cd4c521f9db8b44e0f18722671b739c554c81`; Library ID `libfile_fde3_f-66596d5ddf488191b561a98435cdb743_7fcb90b2e6a8819190102869daee5a3b`. This link-only addition came after archiving.
