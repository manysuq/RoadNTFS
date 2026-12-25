# Packed immutable directory snapshots

The previous fixed 512-entry cache fell back to repeatedly validated I30 traversal for large directories. Packed offset-checked UTF-16 and UTF-8 names increase coverage to up to 4096 entries, bounded by 1 MiB name area and the existing shared 4 MiB mount budget. This is only enabled on immutable read-only mounts; fallback is preserved for incomplete, oversized, malformed or allocation-failed snapshots. Validated MFT sequence and ownership checks remain unchanged.

Native NTFS3 created a disposable synthetic image with 6000 files, including 1200 in one directory and 24 further directories of 200 each. All images remained bitwise unchanged by read benchmarks. QEMU TCG, 2vCPU, CPU6–7, 768 MiB; cold cache reset, warm repeated immediately. Full parser, RO smoke, RW fault, readstress including large folios and standard benchmark all passed.

Raw extended benchmark samples: 192 (baseline single run of three repetitions, packed three independent runs of three repetitions).

| Workload | Cache | Fixed Rust | Fixed ntfs3 | Packed Rust | Packed ntfs3 |
|---|---|---:|---:|---:|---:|
| huge_list1200x3 | cold | 41.205 | 70.596 | 29.447 | 72.568 |
| huge_list1200x3 | warm | 22.904 | 13.436 | 8.086 | 14.822 |
| huge_small1200 | cold | 178.281 | 118.148 | 79.120 | 109.546 |
| huge_small1200 | warm | 10.918 | 9.888 | 11.521 | 11.094 |
| huge_stat1200 | cold | 147.898 | 59.297 | 35.489 | 58.436 |
| huge_stat1200 | warm | 6.659 | 5.726 | 6.613 | 5.655 |
| many_list_stat4800 | cold | 467.713 | 353.964 | 335.107 | 353.966 |
| many_list_stat4800 | warm | 49.506 | 42.940 | 48.110 | 43.219 |
