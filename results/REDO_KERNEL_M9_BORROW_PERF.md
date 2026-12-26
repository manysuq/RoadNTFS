# M9 borrowed writer workspace matched comparison

72/72 actual private normal QEMU rows, six rounds per hot/mixed mode
and 1/32-run layout; same source hashes, module SHA6a953f1d… unchanged.
Same M9 binary with M8a direct-newest optimization in both Rust modes,
borrow flag absent/present. Same explicit O_DSYNC+pwrite+fsync+syncfs,
FIRST map proof on warmed file, WARM second, hot16 and mixed64 ordinary
calls, final durable unmount/drain, independent native/raw validation.
Native in-place fsync does not offer same strict full-DATA transaction.

Medians ms (one physical run / 32 physical runs):

| Workload, mode | FIRST | WARM | SUSTAIN + drain |
| --- | ---: | ---: | ---: |
| Hot merge | 13.408 / 13.181 | 5.943 / 6.008 | 129.903 / 131.101 |
| Hot borrow | 12.919 / 13.296 | 5.871 / 5.912 | 131.758 / 132.940 |
| Hot ntfs3 | 12.407 / 13.518 | 3.636 / 4.544 | 55.709 / 73.118 |
| Mixed merge | 13.065 / 12.956 | 5.850 / 5.850 | 450.088 / 444.248 |
| Mixed borrow | 12.957 / 13.048 | 5.923 / 5.848 | 455.012 / 451.793 |
| Mixed ntfs3 | 12.284 / 14.116 | 3.606 / 4.704 | 209.433 / 206.580 |

Median paired borrow/merge warm .993/.988 hot,1.011/1.002 mixed;
sustained1.029/1.005 hot,1.039/1.022 mixed. Actual counters verify18
aligned borrowed inputs and17 prealloc scratch uses per hot mount,
66/65 per mixed mount, no partial requests in *these timed workloads*;
partial actual correctness separately REDO_M9.md. Same hot5672 sectors,
42 flushes, mixed5776 sectors,162 flushes. No robust latency gain,
slight sustained loss; optional memory/allocation optimization, not
speedup. Native sustained paired2.384/1.804 hot,2.215/2.198 mixed.
All rows retained including severe mixed storage latency outlier; no
filtering. CSV redo-kernel-m9-borrow-matrix.csv, root tmp/redo-overlap-bench-vv29ttm6,
raw transcripts tmp/redo-m9-matrix.log. Next investigate equivalent kernel
PREFLUSH+FUA marker completion, not remove either persistence edge.
