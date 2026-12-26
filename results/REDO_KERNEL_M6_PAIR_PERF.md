# M6 actual matched adjacent synchronous pair

48/48 actual QEMU rows, six rounds per 1/32-run ordinary 128KiB file.
Same private prepared seeds and kernel, randomized order, two real
independent pthread 64KiB pwrite requests on one O_DSYNC FD at adjacent
logical ranges, each followed by fsync and syncfs. FIRST includes first
proof, not cold cache; WARM second pair; 16 repeated pairs plus close and
full durable clean unmount (includes thread setup/join and sample stats).
Complete byte-pattern verification, independent native reopen, exact
physical mapping and bitmap, whole raw outside private log for Rust.
All rows independently matched against successful guest logs and original
seed/module SHA unchanged. No grouping in native baseline.

Medians ms (one physical run / 32 physical runs):

| Mode | FIRST pair | WARM pair | SUSTAIN 16 pairs + drain |
| --- | ---: | ---: | ---: |
| optimized ungrouped redo | 20.523 / 20.499 | 18.750 / 20.215 | 252.604 / 255.826 |
| static adjacent group | 16.135 / 15.408 | 7.325 / 7.272 | 160.949 / 163.767 |
| adaptive adjacent group | 20.272 / 21.796 | 7.422 / 7.490 | 158.524 / 162.648 |
| stock ntfs3 | 14.781 / 17.326 | 5.017 / 5.670 | 83.610 / 98.441 |

Static/native warm median paired ratios1.448/1.301; sustained2.054/1.684.
Static first 32-run paired .887 (6/6 faster), not general native parity.
Real median groups18/18 static,17/18 adaptive,0 ungrouped, adaptive
first direct2. Grouped sustained flush80→42, sectors6720→5672. Warm
single merged pair 4 write I/Os, 272 sectors, 2 flush phases; both actual
arguments separately succeeded. Approximately 61–64% faster warm pair
and 36–38% faster sustained vs our actual ungrouped implementation,
compared same explicit durability fences; native does not provide our
full-DATA strict transaction crash contract. Actual ordinary group
failure and power-cut/recovery proof recorded REDO_M6.md.
CSV redo-kernel-m6-pair-matrix.csv; raw logs tmp/redo-m6-matrix.log,
run root tmp/redo-group-suite-8203ib3r. Next separate experimental
checkpoint-snapshot architecture targets sustained serialization, no
reduction in payload/marker or home/tail durability boundaries.
