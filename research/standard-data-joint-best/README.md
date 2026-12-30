# Cumulative measured Standard candidate, same narrow fixed DATA-only contract

This is a **configuration of already built and individually tested staged research modules**, not a new production driver. It answers a cumulative performance question with a fresh matched comparison instead of chaining medians from different experiments.

Original historical Standard module, exact original source manifest at [standard-data-only](../standard-data-only/tested-sources.json), SHA 1de43731cc9594887bdcf41b5587a9b4836e0795796e70797645cf422fe1abb2. Final candidate is the exact separately built [control-transport module](../standard-data-control-transport/tested-sources.json), SHA 39cc1d47abcb5f7226402edef77f5432aed89f49075e8e96639579bbbcdc3dfa. Its explicit synthetic-only options combine:

- [Grouped disjoint DATA members](../standard-data-grouped/README.md): strict bounds, owner preflight, exact no-overlap, complete folio/BIO completion and checked flush; forward logical gaps can remain separate members in one batch. Same user fsync groups, old g4 often split to 40 internal fences whereas candidate stays 16. G1 remains 64 fences.
- [Immutable exact canonical MFT schedule](../standard-data-plan/README.md): complete initial canonical groups, static byte context key, exact live MFT byte comparison through original scalar coherent native comparator, full current bitmaps, exact final key and original live hit requirement. No skipped bytes, stale lease or permanent references.
- [Exact batched native empty-log scan](../standard-data-plan-transport/README.md) enabled, full actual allocated initialized plain $LogFile 512 pages in 16 bounded coherent read batches and exact all-FF bytes. The separately tested warm MFT hot/folio batch transport is **not enabled** because its isolated results were mixed. MFT transport is scalar.
- [Exact complete control-region transport](../standard-data-control-transport/README.md) enabled: same independently checked initial control bytes and complete live exact reread, temporary locked coherent group reference or exact scalar fallback. The actual scalar reader and scratch-only negative probes were verified separately in shadow; no shadow or negative probes in timed runs.

The two Road arms remain the same deliberately narrow existing allocated aligned full-page DATA overwrite contract: native SI timestamps, namespace, allocator, all metadata and runlists, native and private log/control unmutated. No real media, no normal/default mount or main branch change, no E2/Strict/Witness changes. Stock ntfs3 alters native metadata/timestamps, so its speed is useful context, not rigorously equivalent full NTFS features or crash semantics. No crash, power loss, real-device or general writable recovery qualification; earlier E2 gate remains closed.

Test: exact signed Arch Linux 7.3.8 kernel, Rust1.100.1, GCC16.2.1, QEMU10.0.13 TCG, native ntfs-3g2022.10.3. Fresh synthetic 128MiB regular-file NTFS images, same original native seed bytes cloned for each nine-run cohort, 64 aligned revisiting 16KiB writes (1MiB submitted), identical pwrite/fstat/fsync grouping and ordinary drain. Every original/candidate Road writer must satisfy independent exact whole-image DATA-only oracle derived from original native mapping pairs, current expected control/census and flush counts, host native target/reserve/bitmap, independent stock ntfs3 RO guest readback, and its own clean reopen unchanged. The stock arm gets the same app workload, exact data/reserve/bitmap native verification and RO readback. Three cyclic order rotations per density/group. No speed conclusion from earlier cohorts chained together.

## Actual cumulative matched results

**36/36 actual final normal writer runs** completed (three rotated triples in each of four cohorts). All 24 Road writer postimages exactly match the whole 128 MiB original-mapping DATA oracle (all other bytes including native SI/MFT/mirror/bitmap/reserve/control/native log and untargeted DATA unchanged). All 36 independent stock RO/native host target/reserve/bitmap checks passed, and all 24 Road arms cleanly reopened with unchanged image. Every candidate reported exact complete live canonical MFT and current bitmap/context checks, full initial 512/16 native-log comparison and full 38 control pages per publication, no MFT hot transport and zero shadow/negative probes. Actual physical DATA remains 1024 KiB in both Road arms. Same mount read volume (2428/3464 KiB sparse/dense); candidate cold improvement is not from suppressing IO. Original g1 64 flushes, g4 40; candidate g1 64, g4 16; stock 65/17.

Medians of three runs (wall ms, CPU ms, submitted MiB/s). Warm includes pwrite/fstat/fsync/ordinary drain; mount/open and end-to-end cold are separate, and separate medians need not sum to the cold median.

| Group | MFT | Arm | Warm ms | MiB/s | pwrite ms | fsync ms | Drain ms | Guest CPU ms | Mount/open ms | End-to-end cold ms | Flushes |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | sparse | old | 104.24 | 9.59 | 8.28 | 86.13 | 9.21 | 61.59 | 144.73 | 254.80 | 64 |
| 1 | sparse | final | 99.97 | 10.00 | 7.42 | 79.02 | 10.22 | 50.46 | 73.10 | 173.55 | 64 |
| 1 | sparse | ntfs3 | 74.26 | 13.47 | 8.01 | 58.77 | 7.04 | 29.03 | 31.09 | 105.36 | 65 |
| 1 | dense | old | 140.06 | 7.14 | 7.67 | 121.64 | 9.57 | 100.08 | 193.15 | 333.21 | 64 |
| 1 | dense | final | 135.06 | 7.40 | 7.76 | 116.37 | 10.45 | 89.86 | 136.62 | 266.63 | 64 |
| 1 | dense | ntfs3 | 101.50 | 9.85 | 9.48 | 81.72 | 7.46 | 36.24 | 40.29 | 141.80 | 65 |
| 4 | sparse | old | 72.87 | 13.72 | 7.84 | 55.87 | 8.67 | 48.83 | 157.13 | 232.82 | 40 |
| 4 | sparse | final | 52.75 | 18.96 | 7.54 | 35.26 | 8.48 | 33.41 | 62.71 | 115.49 | 16 |
| 4 | sparse | ntfs3 | 40.21 | 24.87 | 6.79 | 25.99 | 6.54 | 21.46 | 30.89 | 72.03 | 17 |
| 4 | dense | old | 118.14 | 8.46 | 7.41 | 99.70 | 10.38 | 76.37 | 218.75 | 343.36 | 40 |
| 4 | dense | final | 58.53 | 17.08 | 5.87 | 40.49 | 9.89 | 39.03 | 120.85 | 177.01 | 16 |
| 4 | dense | ntfs3 | 46.57 | 21.47 | 7.40 | 31.03 | 7.07 | 23.35 | 35.73 | 86.19 | 17 |

**Cumulative old→final elapsed results in this cohort:**

- g1 sparse/dense warm −4.1% / −3.6% (2/3 paired wins each; sparse trial1 97.43→99.97ms and dense trial3 124.32→141.67ms were worse). Mount −49.5% / −29.3%, end-to-end cold −31.9% / −20.0%.
- g4 sparse/dense warm −27.6% / −50.5%, all six paired Road runs improve. Mount −60.1% / −44.8%, end-to-end cold −50.4% / −48.4%. This is the meaningful structural grouping and exact validation win; g4 dense median throughput on this synthetic workload rose 8.46→17.08MiB/s.
- All 12 paired mounts were faster, 10/12 paired warm runs faster. Stock ntfs3 remains faster by warm wall time in all 12 paired final comparisons; median final is 34.6%/33.1% (g1 sparse/dense), 31.2%/25.7% (g4 sparse/dense) longer than stock. This is measured narrow workload context, not equal full native guarantees. The powerful isolated control phase win is not a license to add percentage gains from different cohorts: g1 cumulative improvement is considerably smaller than the isolated control-only run.
- Final actual candidate aggregate phase medians g1 sparse/dense: controls5.31/5.05ms, live census8.89/47.73ms, native-log scan19.47/18.95ms. G4 controls1.83/1.51ms, live census2.25/11.95ms, log16.02/20.02ms. Exact warm/cold observations and every trial, including outliers, retained in [results.json](results.json).

## Final ordinary EIO and checkpoint

Repeated the identical previously controlled ordinary normal device EIO cases *on the final combined configuration* (four fresh synthetic sparse/dense × targeted second-member normal write completion or checked flush). **4/4 passed**: first and repeated fsync plus next pwrite EIO, summary rc=-5 with zero acknowledged batches/pages; only the eight intended DATA pages could differ, all other raw bytes and native metadata/reserve/bitmap unchanged, stock RO independently verified actual allowed bytes and left image unchanged. Each failure reports actual final options (MFT scalar, complete exact log read, grouped control with one complete 38-page live check, no shadow/negative probes, one exact current census hit). Failed checked flush is not durable success just because bytes completed. No power-loss, crash or dirty native replay qualification.

Reproduce with exact original and final modules built as linked above, `standard-data-only/compare.py --module /original/rust_ntfs.ko --candidate-module /control/rust_ntfs.ko --census-plan --joint-best --density sparse dense --trials 3 --fsync-group 1` and repeat g4 on the synthetic QEMU lab. The identical ordinary EIO runner `standard-data-grouped/fault.py --module /control/rust_ntfs.ko --validation-log --control-grouped` activates exactly the final options. No host block-device input.

**Checkpoint:** all completed evidence and separate candidates remain in draft PR #107; the owner paused further RoadNTFS development after this result. No production merge or deployment. The unfinished native SI/metadata transaction prerequisites, general namespace/allocation writer and crash/real-device recovery guarantees are not solved by this fixed DATA-only speed experiment. The prior [native transaction feasibility gate](../standard-native-si/DESIGN.md) and [native reference lifecycle prerequisites](../standard-native-reference/README.md) remain prerequisites to a credible general native Standard writer.
