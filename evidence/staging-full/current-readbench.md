Combined 53e9294+staging/physical-sort source; one actual matched QEMU boot, 3 repeats each mode/cache, 60 samples, exact matching checks and original RO images unchanged.
| Workload | Cache | Rust ms | ntfs3 ms | native/Rust |
|---|---|---:|---:|---:|
| seq64MiB | cold | 46.633 | 93.031 | 1.99x |
| seq64MiB | warm | 19.968 | 22.365 | 1.12x |
| random4KiB | cold | 392.879 | 379.290 | 0.97x |
| random4KiB | warm | 4.828 | 4.717 | 0.98x |
| list180x10 | cold | 4.985 | 17.408 | 3.49x |
| list180x10 | warm | 0.651 | 3.029 | 4.65x |
| stat180 | cold | 11.337 | 9.648 | 0.85x |
| stat180 | warm | 0.951 | 0.834 | 0.88x |
| small180 | cold | 14.681 | 21.383 | 1.46x |
| small180 | warm | 1.984 | 1.650 | 0.83x |
