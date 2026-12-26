# M5 actual 33-block submit matched guest matrix

36/36 actual QEMU rows, six rounds per 1/32-run ordinary 128KiB file,
randomized within round. Same prepared seeds, actual O_DSYNC full pwrite
then fsync and syncfs, FIRST includes first map proof (not cold cache),
WARM next verified call, 16 repeated same-range calls plus durable
unmount/drain. All sample images and native reads independently
verified; source SHA and module SHA unchanged (REDO_M5.md).
Independent peer matched all rows against distinct raw successful logs.

Medians ms (1 run / 32 runs):

| Mode | FIRST | WARM pwrite | WARM total | SUSTAIN incl drain |
| --- | ---: | ---: | ---: | ---: |
| M4 both | 13.775 / 13.724 | 5.762 / 5.819 | 6.031 / 6.121 | 143.952 / 148.537 |
| M5 batch | 13.193 / 13.083 | 5.573 / 5.576 | 5.871 / 5.852 | 142.104 / 145.751 |
| ntfs3 | 12.496 / 13.976 | 3.273 / 4.188 | 3.612 / 4.575 | 54.569 / 72.525 |

M5/M4 median paired WARM full .966/.956 and sustained .991/.977;
M5/native paired WARM total 1.625/1.287×, sustained 2.613/2.005×.
Warm write I/Os 5→4, same sector and flush counts; sustained median
100→84 (1 run), 255→239 (32); both 5672 sectors, 42 flushes, 13
wholly superseded transactions skipped. No durability reduction.
All rows retained including round2 1-run batch outlier, 56.929ms warm,
1.595s sustained; warm diskstats flush 49ms, cause not established.
Observed modest throughput/latency gain, not parity. Strict complete
DATA redo has stronger crash semantics than ordinary native fsync;
this is workload comparison, not equivalent native crash guarantee.
CSV redo-kernel-m5-matrix.csv; raw logs tmp/redo-m5-kernel-matrix.log
and independent private fixture path tmp/redo-bench-suite-6drsnfac.
