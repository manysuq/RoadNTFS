# Compose the immutable MFT schedule and proven coherent validation transport

The previous [#74 exact validation](../standard-exact-validation/RESULTS.md) already implemented and verified bounded coherent folio groups (exact current bytes compared under temporary folio/BH locks, scalar fallback when unsuitable) and batched exact all-FF native $LogFile admission. It improved mount substantially on its historical cohort and modestly improved dense warm CPU. Those are historical numbers, *not* this experiment. The [immutable MFT schedule candidate](../standard-data-plan/README.md) independently separated logical-to-physical census resolution from current runtime validation, giving a bounded immutable plan with a full static context key and original live canonical MFT, bitmaps and final key. This composition applies the already-proven transport to that plan, rather than inventing another cache mechanism.

## Separate variants and invariants

The source stage asserts the complete exact plan source manifest, plus the prior published #74 transport source hashes. It copies `native_validation.h` from #74 unchanged; extracts the exact, unchanged native-log Rust reader from #74 (no unused dynamic MFT planner needed). The same optional `standard_grouped`, `standard_log_batch`, `standard_validation_shadow` mount-lab module parameters enable independent test variants. The normal Standard source, other modes, closed E2 gate and defaults are unchanged. No real device, deployment or new metadata operation.

- **Transport-only:** the admitted immutable bounded extent schedule and exact static context key are identical to the previous plan. Each ordinary native MFT span uses the verified #74 temporary referenced folio batch: exact expected sequential index, current mapping membership, folio size/private/BH identity, mapped/uptodate/not-dirty/not-write-error, folio and BH trylock and recheck, and exact byte comparison. Every unsuitable/hole/contended ref is released and re-read by the original exact scalar `sb_bread` comparator before advancing. No reference persists between spans, no stale cert or hash, no inference of contents from lock/cache state. Protected home/guard markers, complete current bitmaps and final census key, home/control checks and all DATA map/preflight/completions/checked fence and folio lifetime remain. Aggregate attempted native groups from the transport are checked against the full canonical byte count; separately report the extra static context key comparison.
- **Log-only:** exact prior #74 log reader derives the full native plain initialized allocated logical run coverage once, then its bounded 32-page coherent cached read batches wait every read, recheck native buffer identity/flags under lock and verify every byte is FF. No log reset or replay, no sparse/uninitialized acceptance, no bypass. The MFT hot transport remains scalar, so mount measurements isolate native-log transport and not warm census changes.
- **Shadow:** both options enabled, every coherent MFT span also compared against the exact scalar group comparator, and full native log result compared against the previous original scalar reader. Any disagreement fails closed; these shadow runs are excluded from speed observations.

The existing comparator constructs fresh synthetic 128 MiB regular files, exact per-cohort seed copies, identical app workload and native readbacks. All successful candidate rows require the exact matching immutable plan geometry, flags, full hit/call counts (no replacements), exact canonical comparison bytes, additional context-key bytes, and appropriate log pages and native MFT hot/fallback/actual page counts. Same native timestamp difference with stock ntfs3 as before. No production parity or crash recovery claim.

## Actual shadow evidence

Separate exact Kbuild (Arch 7.3.8, distro Rust 1.100.1, GCC16.2.1, objtool and BTF retained), candidate module SHA 4089087cd621eababd36cf5d840aa13423a69c44ca8402265732b5eaf7ad4f25. Shadow g1 sparse/dense triples **6/6 actual writer runs**; both shadow arms passed exact scalar comparisons for every span and complete log, entire raw image oracle, native stock RO and host target/bitmap/reserve, clean reopen; same checks passed baseline. Stock arms native read-only verified. Both shadow arms' 64 user fsync groups returned 64 checked batches, 256 pages and 1MiB physical DATA.

| Shadow density | Canonical MFT + final key/bitmap bytes | Extra full static context bytes | Current ordinary MFT groups | Coherent span calls | Hot exact groups | Scalar fallback | Entire native log |
|---|---:|---:|---:|---:|---:|---:|---|
| sparse | 5,571,200 | 262,144 | 1,088 | 128 | 1,088 | 0 | 512 pages / 16 batches |
| dense | 72,688,256 | 262,144 | 17,472 | 640 | 17,472 | 0 | 512 pages / 16 batches |

This is actual current byte coverage, not content inferred from earlier admission. Shadow equality was additionally checked by the existing scalar path, not counted as primary hot groups. Do not compare dual-path shadow wall time to any single-path speed result.

## Current matched transport-only matrix (warm)

**36/36 actual final writer runs** (three rotated triples for g1/g4 sparse/dense). All 24 Road arms independently match the full 128 MiB original-mapping DATA oracle, all 36 native stock RO and host target/bitmap/reserve checks pass, all 24 Road clean reopens unchanged. Both Road modes use the scalar log reader in this comparison. All 64/16 checked batches and flushes, 256 pages, 64/40 members and 1MiB physical DATA unchanged. Candidate every publication hits the exact current census and the static context; no replacement. Stock has different native timestamp effects.

| Group | MFT | Arm | Warm ms | MiB/s | pwrite sum ms | fsync sum ms | Drain ms | Guest CPU ms | Mount/open ms |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | sparse | scalar plan | 95.54 | 10.47 | 6.73 | 78.69 | 9.68 | 59.72 | 145.00 |
| 1 | sparse | transport | 96.26 | 10.39 | 7.50 | 80.10 | 9.12 | 59.17 | 156.05 |
| 1 | sparse | ntfs3 | 83.02 | 12.05 | 8.21 | 67.03 | 6.59 | 31.31 | 33.60 |
| 1 | dense | scalar plan | 144.12 | 6.94 | 7.27 | 123.57 | 9.33 | 102.10 | 192.54 |
| 1 | dense | transport | 137.99 | 7.25 | 7.72 | 119.49 | 9.38 | 93.24 | 225.27 |
| 1 | dense | ntfs3 | 106.24 | 9.41 | 8.64 | 87.24 | 8.71 | 38.37 | 40.50 |
| 4 | sparse | scalar plan | 47.99 | 20.84 | 6.01 | 31.65 | 8.76 | 32.46 | 145.81 |
| 4 | sparse | transport | 49.71 | 20.12 | 6.23 | 31.98 | 8.18 | 32.59 | 149.55 |
| 4 | sparse | ntfs3 | 46.76 | 21.39 | 6.54 | 32.29 | 7.42 | 21.56 | 34.79 |
| 4 | dense | scalar plan | 58.05 | 17.23 | 6.15 | 42.69 | 9.47 | 42.72 | 228.84 |
| 4 | dense | transport | 64.22 | 15.57 | 7.41 | 47.19 | 9.12 | 44.90 | 209.69 |
| 4 | dense | ntfs3 | 60.80 | 16.45 | 8.80 | 33.71 | 8.81 | 33.06 | 45.73 |

Warm medians: sparse g1 +0.8%, g4 +3.6% elapsed compared with scalar plan; dense g1 −4.3% (CPU −8.7%), dense g4 +10.6%. Pair variation: dense g1 candidate 137.99/126.15/164.77 vs baseline 150.24/144.12/130.14; dense g4 candidate 70.40/56.30/64.22 vs baseline 57.67/73.02/58.05. Candidate dense measured internal census median 36.06 ms g1 / 10.63 g4, sparse 6.84/2.50 ms; scalar baseline not instrumented with those same phase counters so do not claim a precise phase reduction from a different cohort. The verified temporary coherent transport is an optional candidate, not an unconditional warm improvement. Do not select it as a new default based on these results.

## Independent log-only matrix (mount)

**18/18 actual final writer runs** (three rotated g4 triples per density), same raw-image/full native checks and exact 16 checked batches/flushes. Both Road arms use the scalar MFT transport and immutable admitted schedule; only the full native empty-log reader changes. Mount/open includes full actual admission and file open, separately reported warm wall includes pwrite/fstat/fsync/drain.

| MFT | Arm | Mount/open ms | Warm ms | Native-log scan ms (candidate only) |
|---|---|---:|---:|---:|
| sparse | scalar plan, scalar log | 146.66 | 52.14 | — |
| sparse | batched log | **76.94** | 49.21 | 21.09 |
| sparse | ntfs3 | 34.14 | 41.97 | — |
| dense | scalar plan, scalar log | 230.88 | 62.30 | — |
| dense | batched log | **121.82** | 65.10 | 20.19 |
| dense | ntfs3 | 34.54 | 45.05 | — |

Mount/open −47.5% sparse and −47.2% dense, all six paired Road comparisons faster. Candidate still scans **512 pages / 16 batches**, full actual all-FF bytes, same native initial allocation proof. Sparse paired mount 146.66/138.42/151.52→76.94/60.41/84.14ms; dense 230.88/277.19/222.01→121.82/121.64/147.39ms. This is a credible cold-path improvement in the current cohort, *not* a warm throughput improvement or general NTFS parity. Mount remains much slower than stock, and this lab cannot provide native metadata journaling or unclean replay.

Full raw [results.json](results.json) and exact [source manifest](tested-sources.json). Build stage separately, use `standard-data-only/compare.py --module /plan/rust_ntfs.ko --candidate-module /transport/rust_ntfs.ko --census-plan --validation-mode transport --density sparse dense --trials 3 --fsync-group 1` and repeat g4; use `--validation-mode log --fsync-group 4` for the separate cold comparison. Shadow `--validation-mode shadow --trials 1 --fsync-group 1` and exclude that dual-path wall from timing.

Repeated the same previously controlled ordinary normal device write-completion and checked flush EIO trials with both transport/log options explicitly enabled (four fresh synthetic sparse/dense cases). **4/4 passed**: first and repeated fsync and next pwrite returned EIO, summary rc=-5 with zero acknowledged batches/pages, all bytes outside the eight intended DATA pages remained exact, stock read-only independently verified actual allowed bytes and unchanged metadata. The validation summary independently confirms both options, one exact complete live census hit, 4096 context bytes and complete native-log read in each failure case. No crash qualification. Reproduce using the existing controlled EIO runner with `--validation-both` on this separately built module.
