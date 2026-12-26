# M8 final-home merged completion batches: actual matched comparison

72/72 actual normal private QEMU rows, six rounds per workload/layout/mode,
exact same M7 1/32-run seeds, module SHA6781ba85… unchanged, no delay or
throttle. Hot 16 repeated 128KiB and mixed64 32KiB/4KiB calls, all O_DSYNC,
explicit fsync+syncfs, FIRST/WARM 128KiB, final full clean drain; independent
native and raw expected image verification. Compare same M8 binary with
merge flag absent (M7 overlap) or present, plus native. Native ordinary
in-place fsync does not guarantee same complete old/new DATA transaction.

Medians ms (one physical run / 32 physical runs):

| Workload, mode | FIRST | WARM | SUSTAIN + drain |
| --- | ---: | ---: | ---: |
| Hot overlap | 12.723 / 13.119 | 5.804 / 5.898 | 131.247 / 132.268 |
| Hot merge | 12.904 / 13.158 | 5.836 / 5.909 | 130.786 / 132.048 |
| Hot ntfs3 | 12.049 / 13.751 | 3.726 / 4.516 | 55.227 / 71.921 |
| Mixed overlap | 12.772 / 13.294 | 5.906 / 5.921 | 463.603 / 453.395 |
| Mixed merge | 13.104 / 13.243 | 5.788 / 5.932 | 456.443 / 453.485 |
| Mixed ntfs3 | 12.060 / 14.391 | 3.545 / 4.595 | 203.910 / 209.969 |

Median paired merge/overlap sustained hot .997/1.015 (3/6 faster both),
mixed .986/.996 (5/6,4/6), no robust substantial elapsed gain. Mixed
actual median write I/Os365→332 and620→596, sectors5968→5776, same162
flushes; 63 omitted postimages and 17 complete merged batches over full
mount. Hot same84/239 writes, 5672 sectors, 42 flushes, 416 omitted and
5 merged batches, earlier whole-record coalesce already optimal there.
M8/native sustained paired2.382/1.848 (hot),2.252/2.179 (mixed). All actual
correctness and I/O reduction preserved; not a new unconditional speed
claim or default. Keep all observations. CSV redo-kernel-m8-merge-matrix.csv;
raw transcript tmp/redo-m8-matrix.log, run root tmp/redo-overlap-bench-_f9my8su.
Next direct newest-plan when it covers whole prefix avoids pack overhead;
separate copyless ordinary full input/workspace option, no barrier change.
