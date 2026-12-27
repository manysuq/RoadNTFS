# Actual wide pwrite and grouped fsync on the sliding native reserve

Experimental descendant of #36, still a single registered/preallocated 16 MiB target and 256 KiB logical scratch. The previously inherited VFS collector could build a 4096-page writeback while this exchange can admit at most 64 pages per DATA decision. This version caps each captured writeback and its heap DATA allocation at the actual 64-page scratch capacity. VFS can drain one **user** fsync through several properly fenced decisions. The code does not promise atomicity of the entire fsync group or arbitrary fragmented writes.

For each already verified immutable native destination plan, scalar completes each block separately; vector submits groups of up to 32 blocks through the existing checked buffer-head batch, validates each destination, and waits for all blocks. No data fence is skipped; each completed batch still precedes durable ownership selection. The new grouping does not bypass the block device buffer cache.

The ordinary test issues sixteen actual 128 KiB O_RDWR pwrite syscalls, not a reconstruction from 4 KiB syscalls. Two fsyncs over 1 MiB each yield eight 64-page DATA decisions. All 2 MiB of new data/16 MiB complete native file, the entire driver-specific spare, both ordinary native runlists, allocation bitmap and final read-only stock ntfs3 roundtrip pass. Both Road modes produce identical complete clean volumes. One matched 3-arm smoke is not a robust latency estimate; raw timings [here](ordinary-group.json). Warm interval includes close and clean unmount; cold interval is also recorded. No production recovery or general parity claim.

## Three 3-arm rounds per fsync policy

Each cohort rotates vector Road, scalar Road and stock over identical freshly copied source bytes. The entire native target/spare/bitmap is checked after every timed guest, and a stock kernel checks clean Road output separately. Freshly formatted fixture timestamps can differ *between* cohorts; no claim that their final whole-image hashes match each other. In each cohort all six Road volumes (including both owners and private control) are byte-identical after clean drain.

| 128 KiB calls per fsync | driver | median warm through drain (ms) | median cold through drain (ms) | block writes (KiB) | block flushes |
|---:|:---|---:|---:|---:|---:|
| 1 | vector | 157.90 | 547.49 | 2224 | 38 |
| 1 | scalar | 228.32 | 573.02 | 2224 | 38 |
| 1 | stock | 119.96 | 189.72 | 2176 | 17 |
| 8 | vector | 171.73 | 483.04 | 2160 | 22 |
| 8 | scalar | 232.85 | 672.18 | 2160 | 22 |
| 8 | stock | 70.84 | 138.01 | 2064 | 3 |
 
Warm vector/stock per paired round: **1.687/1.773/0.953×** for fsync after every pwrite and **3.223/1.736/2.822×** for fsync after every eight. Vector/scalar: 0.886/0.650/0.814× and 0.347/0.562/1.125× respectively. Cold includes this strict private mount's full 16 MiB DATA scan. A single earlier 1.37× smoke on grouped writes was not representative; these distributions do not establish native parity. Lower flush count alone is not a latency speedup. Two fsyncs per grouped run are too few to publish a percentile. [All 18 timed guests, stages, individual syscalls and checksums](paired-128k.json).

## Repeated 128 KiB overwrite before fsync

Sixteen 128 KiB application writes target the **same** 128 KiB. Eight pwrite calls per fsync, two separate acknowledgements: 2 MiB submitted, only 256 KiB of final dirty folios across both groups. The vector kernel selected 32 pages twice, not eight independent versions per call. Warm vector/stock ratios per paired round: 1.818/0.882/1.474×. Vector wrote 320 KiB in 10 flushes; stock wrote 272 KiB in 3 flushes. Both private writer variants have identical post-drain volume bytes. This is overwrite coalescing, **not** 2 MiB of independently acknowledged durable throughput. [All nine ordinary matched guests](hot-repeat-128k.json).
