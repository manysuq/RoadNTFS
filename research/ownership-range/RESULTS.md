# Compact range: measured, not production qualified

Three alternating guest pairs, independently seeded disposable 128 MiB regular
images; Linux 7.3.8-arch1-1 QEMU TCG, stock ntfs3 vs the compact buffered
range fixture. Each fresh image: 16 epochs, each with two separate aligned
4 KiB pwrites (one low, one high in the same 16 MiB file) followed by fsync,
then close and clean unmount including all pending checkpoints. All six final
files and all volume allocation bitmaps matched an external expectation. This
is a small virtual lab result, not physical-media latency or general NTFS
throughput.

| guest metric, median | compact RoadNTFS S | ntfs3 |
|---|---:|---:|
| User data | 128 KiB | 128 KiB |
| Through last fsync (pwrite + fsync loop) | 189.7 ms | 45.1 ms |
| Through final drain | 209.7 ms | 58.5 ms |
| Guest disk writes incl. final drain | 960 KiB | 256 KiB |
| Guest disk flushes incl. final drain | 160 | 17 |

Ratios of paired total times (RoadNTFS/ntfs3): 2.90, 4.10, 3.92; median
3.92. Ratio of the two independently rounded median durations is instead
3.58. These are different summaries. Full sector counts and raw nanoseconds
are in [range-paired-results.json](range-paired-results.json).

The independent after-fsync/restart check and stock ntfs3 read-only open
passed in the shared native-MFT layout. The compact wire embeds mask/geometry
in one page; it no longer writes nine pages of separately reconstructible
metadata just to represent that decision. Actual shadow DATA is two pages
rather than the former whole 16 MiB; 2,048× less *payload submission* is not
a 2,048× speedup. Ten device flushes per epoch and 7.5× gross write
amplification are the next limitations. Mixed F/S, real-device durability,
power-loss reordering and multi-inode support are not qualified here.
