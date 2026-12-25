675 samples, 3 independent paired QEMU boots, 5 rotated repeats per mode/workload per boot. Stable module SHA256 dd888d88ab28fafeb66057c0704417544aac08eded8002bd4e34b42397ff6372.

All-sample medians in milliseconds (lower is better). Logical accepted MiB/s includes repeated writes and final fsync, not physical device bytes.
| Workload | Stable32 ms | New32 ms | 64 ms | 128 ms | ntfs3 ms | Stable / 128 | ntfs3 / 128 | 128 MiB/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| seq4k256 | 19.423 | 18.739 | 18.524 | 17.978 | 9.789 | 1.08x | 0.54x | 55.62 |
| window-random4k256 | 14.551 | 14.364 | 14.091 | 14.062 | 8.841 | 1.03x | 0.63x | 71.11 |
| random4k128 | 8.326 | 8.407 | 8.139 | 8.167 | 8.171 | 1.02x | 1.00x | 61.22 |
| partial257x128 | 3.137 | 2.995 | 3.184 | 2.825 | 3.504 | 1.11x | 1.24x | 11.11 |
| odsync4k64 | 147.397 | 145.140 | 147.404 | 145.432 | 163.704 | 1.01x | 1.13x | 1.72 |
| seq4k1024 | 42.781 | 41.311 | 39.444 | 36.667 | 25.876 | 1.17x | 0.71x | 109.09 |
| random4k512 | 24.374 | 25.107 | 23.762 | 23.199 | 15.445 | 1.05x | 0.67x | 86.21 |
| partial257x1024 | 8.617 | 8.157 | 8.104 | 7.544 | 7.532 | 1.14x | 1.00x | 33.27 |
| repeat-random4k1024 | 37.826 | 37.678 | 18.422 | 18.221 | 19.303 | 2.08x | 1.06x | 219.53 |

Each boot's median native / wide128 time ratio (>1 means wide128 was faster in this paired workload):
| Workload | Boot 1 | Boot 2 | Boot 3 |
|---|---:|---:|---:|
| seq4k256 | 0.58x | 0.54x | 0.71x |
| window-random4k256 | 0.63x | 0.61x | 0.63x |
| random4k128 | 1.00x | 1.03x | 0.94x |
| partial257x128 | 1.26x | 1.18x | 1.25x |
| odsync4k64 | 1.15x | 1.11x | 1.14x |
| seq4k1024 | 0.72x | 0.69x | 0.66x |
| random4k512 | 0.70x | 0.67x | 0.65x |
| partial257x1024 | 1.03x | 0.97x | 0.92x |
| repeat-random4k1024 | 1.13x | 1.07x | 1.00x |
