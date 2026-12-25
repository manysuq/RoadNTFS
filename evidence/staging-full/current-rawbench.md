225 samples, 1 independent paired QEMU boots, 5 rotated repeats per mode/workload per boot. Stable module SHA256 dd888d88ab28fafeb66057c0704417544aac08eded8002bd4e34b42397ff6372.

All-sample medians in milliseconds (lower is better). Logical accepted MiB/s includes repeated writes and final fsync, not physical device bytes.
| Workload | Stable32 ms | New32 ms | 64 ms | 128 ms | ntfs3 ms | Stable / 128 | ntfs3 / 128 | 128 MiB/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| seq4k256 | 19.689 | 19.418 | 19.335 | 18.991 | 9.173 | 1.04x | 0.48x | 52.66 |
| window-random4k256 | 15.242 | 13.163 | 13.214 | 11.042 | 8.780 | 1.38x | 0.80x | 90.56 |
| random4k128 | 8.664 | 8.851 | 8.738 | 7.510 | 8.116 | 1.15x | 1.08x | 66.58 |
| partial257x128 | 2.972 | 2.914 | 2.852 | 2.896 | 3.498 | 1.03x | 1.21x | 10.83 |
| odsync4k64 | 151.342 | 152.936 | 153.618 | 147.319 | 176.273 | 1.03x | 1.20x | 1.70 |
| seq4k1024 | 43.671 | 41.097 | 40.181 | 36.542 | 26.510 | 1.20x | 0.73x | 109.46 |
| random4k512 | 24.021 | 25.675 | 24.043 | 20.739 | 16.397 | 1.16x | 0.79x | 96.44 |
| partial257x1024 | 8.952 | 8.279 | 8.159 | 7.306 | 7.724 | 1.23x | 1.06x | 34.35 |
| repeat-random4k1024 | 39.404 | 36.741 | 18.330 | 18.478 | 19.307 | 2.13x | 1.04x | 216.47 |

Each boot's median native / wide128 time ratio (>1 means wide128 was faster in this paired workload):
| Workload | Boot 1 |
|---|---:|
| seq4k256 | 0.48x |
| window-random4k256 | 0.80x |
| random4k128 | 1.08x |
| partial257x128 | 1.21x |
| odsync4k64 | 1.20x |
| seq4k1024 | 0.73x |
| random4k512 | 0.79x |
| partial257x1024 | 1.06x |
| repeat-random4k1024 | 1.04x |
