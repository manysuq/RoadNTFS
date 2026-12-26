# Actual cold distinct 16 MiB buffered stream baseline

Source `ac00d6a`, exact normal 32-page buffered module
`fa9bac9284f4490400ec1aa1907931e7e437c75368bb1c090aa358ccb73a10c5`.
Same explicitly initialized ordinary synthetic volume, one contiguous fixed 16 MiB
file (owner 64, sequence 1); source image SHA256
`833df24acffe7c7b28e6571eb35de8373b4b2a401675e1370a7cdbbba9edfa64`.
Actual private QEMU, 2 vCPUs pinned 8-9, same ordinary O_RDWR (no O_DSYNC,
O_SYNC, O_DIRECT), 128 distinct 128 KiB writes, deterministic high entropy,
one serial or four persistent lanes, separate final fsync and clean unmount.
First/warm writes touch the same initial lane range; no warming whole file.
Native ntfs3 control uses identical bytes, maps and entry points. 24/24 exact
rows (6 randomized rounds x 2 workloads x 2 policies), all complete final raw
file, allocation/map checks and final native read pass; old strict module not
used for comparison. No host device/mount/install, no claim of real hardware.

CSV `tmp/packed-buffered-stream-bench-suite-xtukp9r6/matrix.csv` SHA256
`37cb04721b47d74959d60da647f6fe8136c3dc367596f06f7cf4b371b4c01eed`;
log `tmp/stream-baseline-qualified24.log`. Independently recomputed by peer.

| work | acceptance median ms buffered/native | fsync median ms | total with drain median ms | paired median ratios acceptance/fsync/total |
|---|---:|---:|---:|---:|
| serial | 534.384 / 25.538 | 890.228 / 27.199 | 1463.349 / 65.359 | 20.611 / 32.112 / 22.235 |
| 4 lanes | 534.116 / 36.216 | 906.998 / 24.274 | 1754.540 / 73.726 | 14.507 / 37.924 / 24.137 |

Independent per-column medians need not sum. Median actual guest reads
4064/3968 vs zero, write sectors 67760/32784, flush completions 300/2,
128 WB authorities / 4096 postimages per sustained stream. This is a genuine
ordinary API bottleneck, not the earlier incomparable strict-per-syscall
acceptance path. The hot/repeated 144-row test is separately useful but cannot
stand in for a unique streaming write. The key mechanisms are unnecessary
cold full-page RMW and 32-page writeback granularity; subsequent isolated
wide branch addresses both while retaining ordered payload/cert persistence,
full native drain and error contract.
