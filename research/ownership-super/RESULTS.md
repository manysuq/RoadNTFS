# Superseded native HOME: measured warm and cold costs

Three alternating paired fresh QEMU/TCG regular-image trials on the same Arch kernel. After mounting and opening, write two discontiguous 4 KiB pages per fsync, 16 epochs, then count final checkpoint/drain/close. Sizes are guest block counters (512-byte sectors), not estimated NAND traffic.

| Median over three | RoadNTFS | stock ntfs3 |
|---|---:|---:|
| Write+fsync interval | 91.8 ms | 43.8 ms |
| Write+fsync+final drain | 124.9 ms | 61.4 ms |
| Device writes incl. drain | 304 KiB | 256 KiB |
| Flushes incl. drain | 38 | 17 |
| Cold mount+open | 1,063 ms | 60 ms |
| Cold mount reads | 16.27 MiB | 224 KiB |
| Cold mount through final drain | 1,198 ms | 122 ms |

Paired warm total-time ratios: 2.49, 1.98, 1.63 (**median 1.98× longer**). Paired mount-to-drain ratios: 11.73, 8.88, 8.61 (**median 8.88× longer**). Ratios of medians can differ. The exact ordered checksum table is rebuilt by reading the *entire* target at cold mount — this is the major cost, not a result to leave out. The same ordinary case at #21 used 416 KiB/52 flushes; this branch used 304 KiB/38 (−26.9% of each), without claiming physical-device speed or stronger measured fault coverage. See [all six raw cases](super-paired-results.json).
