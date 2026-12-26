# M7 normal kernel overlapping checkpoint: hot and mixed

72/72 actual private QEMU rows, six rounds per workload, mode and 1/32-run
layout. Exact normal module SHA0d0d2684… and prepared seed hashes unchanged,
no test-only delay marker, no virtual throttling. All actual QEMU readback,
independent native remount, raw/logical/bitmap/mapping checks. Both
workloads FIRST and WARM are 128KiB O_DSYNC+pwrite+fsync+syncfs, FIRST
includes map proof on warmed file (not cold cache). Hot SUSTAIN16 full
repeated writes. Mixed SUSTAIN64 cycles of four disjoint 32KiB quarters
then four 4KiB updates, 1152KiB logical payload total, each O_DSYNC and
both durability fences. Both timers include final full clean unmount and
snapshot/suffix drain. Mixed expected last bytes reconstructed independently
from identical initial WARM postimage, all calls succeeded. Native
in-place fsync semantics are not equivalent strict full-DATA old/new.

Medians ms (one physical run / 32 physical runs):

| Workload, mode | FIRST | WARM | SUSTAIN + drain |
| --- | ---: | ---: | ---: |
| Hot M5 batch | 12.987 / 13.097 | 5.861 / 5.935 | 141.815 / 146.032 |
| Hot M7 overlap | 13.217 / 13.088 | 5.888 / 5.885 | 131.356 / 132.527 |
| Hot native ntfs3 | 12.584 / 14.531 | 3.675 / 4.688 | 55.427 / 73.265 |
| Mixed M5 batch | 12.845 / 13.357 | 5.919 / 6.005 | 505.095 / 500.139 |
| Mixed M7 overlap | 13.043 / 13.910 | 5.914 / 5.958 | 453.882 / 450.569 |
| Mixed native ntfs3 | 12.552 / 14.486 | 3.736 / 4.615 | 207.061 / 211.208 |

Median paired M7/M5 hot sustain .926/.912, mixed .905/.907; warm
essentially unchanged. M7/native hot paired warm1.588/1.262, sustained
2.368/1.824; mixed sustained2.154/2.154, not native parity. Same median
hot I/O sectors5672, flush42, writes84/239. Same median mixed sectors5968,
flush162, writes365/620. Actual hot median home ACKs before worker home
completion1/1.5, appends before retirement4/4; mixed1.5/2.5 and16/17.
Latency/stall reduction not fewer durability phases. Preserve all rows,
including naturally slow guest/storage observations, no outlier filtering.
CSV redo-kernel-m7-overlap-matrix.csv, root tmp/redo-overlap-bench-95xnfo5r,
raw transcripts tmp/redo-m7-matrix.log. Correctness natural and separate
liveness delay-only test evidence REDO_M7.md. Next candidate exact final
postimage across multiple committed records, preserve strict markers/tail.
