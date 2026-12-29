# Exact validation result, same bounded Standard contract

The native metadata producer from #73 remains a separate unsolved prerequisite. No timestamp or other native metadata mutation was added. Both Road arms use the **same frozen-SI fixed allocated DATA-only overwrite contract**, exact live ownership admission, ordinary DATA completion and one checked flush per batch. Only the read-only validation transport/planning changed. Stock contextual numbers are not equivalent feature/guarantee comparisons.

## Verification

The source from a155085 built under Arch Linux 7.3.8.arch1-1 with Rust 1.100.1, then ran in QEMU 10.0.13 TCG. Model: generated 128 MiB regular-file NTFS images with 4 KiB clusters, 512-byte logical sectors, sparse / 1,024-bystander dense MFT, identical 64 serial 16 KiB high-entropy revisit overwrites + individual fsync; three rotated triples per cohort. Prepared regular-file image copies are flushed alike before boot. No fault injection, real devices, native log writes, or production change.

- Two ordinary clean shadow runs pass: exact native-log scalar and grouped verification agree, and every grouped native MFT span is compared against the scalar reader. Both independently read back through native distro NTFS3 and reopen cleanly.
- All **18/18** final runs pass; all 12 Road arms independently match the entire 128 MiB oracle (only the expected allocated DATA bytes change), all 18 native readonly boots pass, all 12 Road clean reopens preserve the exact image.
- Every final optimized run compares the entire native log: **512 pages / 16 groups**, same read volume as baseline. Every final optimized run has 64/64 exact live ownership snapshot hits, no replacement census after admitted mount, **5,571,200 / 72,688,256 compared bytes** (sparse/dense, MFT plus exact key and bitmap data), native span page counts equal scalar native-block counts and hot+fallback counts exactly cover them. No stale authority inference.
- Whole-image/native-stream checks enforce unchanged native timestamps, runlists, FILE records, volume/mirror, native log, owner/bitmap, reserve and control bytes. Error and ordinary flush contract unchanged.

Source and module digests: [tested-sources.json](tested-sources.json). Development shadow's first checker incorrectly omitted key and bitmap bytes in its expected statistic; the kernel and native readbacks had passed, but that run is not in final evidence. Corrected exact counter arithmetic and rechecked buffer identity under lock before final shadows/matrix.

## Matched timings

Medians of three runs in each cohort. Warm includes all writes, fsyncs and ordinary drain. Mount includes file open. Guest CPU is the measured writing process CPU. Write volume and flush count are observed guest diskstats, not write throughput inferred from time.

| Cohort / arm | Warm ms | Mount/open ms | Cold ms | Guest warm CPU ms | Hot fsync median ms | Warm write KiB | Flush |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sparse #72 baseline | 119.88 | 192.66 | 310.18 | 78.85 | 1.341 | 1024 | 64 |
| Sparse candidate | 123.17 | 84.02 | 205.06 | 77.44 | 1.392 | 1024 | 64 |
| Sparse ntfs3 (context) | 99.49 | 41.41 | 140.42 | 40.50 | 1.031 | 1528 | 65 |
| Dense #72 baseline | 196.59 | 235.73 | 434.99 | 149.50 | 2.258 | 1024 | 64 |
| Dense candidate | 176.82 | 148.65 | 326.46 | 124.80 | 2.161 | 1024 | 64 |
| Dense ntfs3 (context) | 102.03 | 40.58 | 142.61 | 39.52 | 1.084 | 1536 | 65 |

Same-contract baseline → candidate:
- Sparse mount/open **-56.4%**, cold **-33.9%**; warm **+2.7%** (not a warm improvement).
- Dense mount/open **-36.9%**, cold **-25.0%**, warm **-10.1%**; warm guest CPU 149.50 → 124.80 ms. Two dense pairs improve warm elapsed, one is essentially unchanged (176.64 vs 176.82 ms).
- Optimized entire-log read median 20.88/25.94 ms; exact repeated live census median 8.72/53.92 ms across the 64 fsync workload. Mount-read volume unchanged at 2428/3464 KiB in both Road arms. The win comes from larger coherent reads and fewer cache reference trips, not from suppressing comparisons.

Candidate sparse warm values 121.05–124.26 ms; dense 167.98–177.80 ms. Stock context still has different native timestamp effects and cannot establish equivalent native Standard parity. No further performance conclusion about native SI journaling can be drawn from this frozen-timestamp lab. #73's native LFS transaction, restart/tail, checkpoint, bootstrap and volume-state prerequisites remain.

Raw [sparse-matrix.json](sparse-matrix.json), [dense-matrix.json](dense-matrix.json), [shadow.json](shadow.json).
