# Immutable complete canonical MFT extent schedule

Separate Standard fixed allocated DATA-only research candidate built from the exact [grouped source manifest](../standard-data-grouped/tested-sources.json). The [phase profile](../standard-data-phase/README.md) found dense live census the largest density-dependent warm cost (44.74 ms of 114.08 ms internal publication in grouped g1, 13.00 ms of 40.95 ms in grouped g4), while the independent DATA target mapping is negligible. Sparse is different: repeated full controls and actual I/O dominate. This candidate isolates logical-to-native census resolution and exact contiguous transport call shape; it does not add a different writable path or speed up the separately expensive empty native log mount scan.

## Architecture

- The original initial complete canonical MFT capture, current bitmaps, all owner/allocation/native alias/protection checks, and exact final key are unchanged. Only after that succeeded, resolve **every** canonical group using the very same `census_group` used for initial capture. The immutable bounded plan contains explicit entries for home/guard substitutions, and coalesces only adjacent disk and canonical logical bytes up to 128 KiB. It handles the exact initialized partial final record group, checks all logical coverage and physical bounds, and rejects physical overlap at admission. Maximum 1024 groups; no new on-disk fields or user-selected plan.
- A separate 4096-byte static key contains the full original serialized non-bitmap context (same geometry, Volume MFT run storage, owners/sequences/ranges, protected groups, bound extents, zero bitmap locator slots). Compare this entire key to the admitted copy **before** using any scheduled offset. The stored raw bytes and schedule are mount-owned only, invalidated with the original census-valid state. No stale certificate, generation/hash shortcut or permanent buffer/pointer pin.
- Every publication still runs `standard_home` and `standard_controls`, and the entire current canonical MFT comparison under the existing mount writer lock. Every ordinary scheduled group uses the original exact coherent `sb_bread` / memcmp / brelse comparator; a C extent call merely loops over the same bounded groups rather than re-resolving and crossing Rust/C for each page. Special markers check exactly the same home/guard bytes as before (actual home and guard were already independently checked). Each live bitmap is read again and its exact bytes and native locators still enter the original complete final key. Any changed bytes or context is not accepted as a prior hit; the original Standard outer gate rejects a new census/no exact hit after admission. The unchanged target DATA mapping, preflight, folio ownership/completions, fence and error latch remain.
- The private plan and static key add 28,688 bytes *per* current and saved census allocation (57,376 bytes total). Plan extents are serialized into those existing heap-owned allocations. No local large array. Source manifest changes exactly vfs.c, guest_swap_kernel.h, guest_swap_rust.rs and the new pure Rust standard_plan.rs; old stage, all Strict/Witness/E2 code and defaults remain unchanged.

## Verification so far

Pure Rust unit tests (3 actual, including maximum 1024 disjoint groups, full/partial/special exact coverage, overlap/bounds/malformed coverage refusal **before compare callbacks**, callback mismatch and ordinary I/O error propagation). Exact signed distro Rust 1.100.1 host tests using system BFD linker. Full Arch 7.3.8 Kbuild module, Rust 1.100.1, GCC16.2.1, objtool and BTF retained; no new large stack warning. Observed local Rust census_snapshot entry frame (push/sub only) 264→360 bytes; scheduled compare 168 bytes and C extent function 48 bytes, **not** a proof of the complete kernel stack. This is separate from the closed experimental E2 gate.

Actual smoke sparse and dense g4 matched triples (6/6) passed full raw image oracle for both Road modes, independent stock native readonly and host target/bitmap/reserve verification, clean reopen. Sparse 77 records/20 canonical groups→5 schedule entries; dense 1101 records/276 groups→13 entries. This ratio describes plan entries, not literal C call count (special entries are checked in Rust). All canonical bytes still compared, 16 checked batches and flushes, 40 members, 256 pages, 1 MiB physical DATA in both Road modes. No performance conclusion from the smoke pair.

## Actual full matrix and controlled ordinary device failures

Same signed distro kernel and QEMU 10.0.13 TCG, fresh 128 MiB regular-file NTFS clones, sparse/1024-bystander dense MFT, 64 revisiting 16KiB writes (1 MiB), fstat/fsync grouping/ordinary drain. Three counterbalanced triples per group/density on identical native seed bytes. No production or real device, no interrupted/power-loss replay. Stock changes native SI times; both Road arms freeze them exactly, so stock is speed context, not identical complete NTFS semantics.

**36/36 actual final writer runs passed**, all 24 Road arms independently match the entire raw-image oracle based on original native mapping pairs, all 36 native stock RO and host target/reserve/bitmap checks passed, all 24 Road clean reopens unchanged. Both Road modes have exactly the same 64 or 16 checked batches and flushes (g1/g4), 256 pages, 64/40 members, 1MiB physical DATA, unchanged native log and all metadata. Every plan arm reported actual complete canonical record/group coverage. Source/module hashes and every trial including outliers are in [results.json](results.json).

Warm median (ms, includes pwrite/fstat/fsync and drain), throughput (submitted MiB/s), CPU and mount wall (separate):

| Group | MFT | Arm | Warm ms | MiB/s | pwrite sum ms | fsync sum ms | Drain ms | Guest CPU ms | Mount/open ms |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | sparse | grouped | 96.53 | 10.36 | 7.22 | 78.31 | 8.75 | 60.22 | 135.11 |
| 1 | sparse | plan | 101.63 | 9.84 | 7.01 | 84.86 | 10.29 | 61.10 | 165.55 |
| 1 | sparse | ntfs3 | 79.33 | 12.60 | 7.77 | 63.61 | 6.78 | 28.63 | 33.27 |
| 1 | dense | grouped | 149.25 | 6.70 | 7.81 | 132.09 | 9.68 | 107.80 | 235.49 |
| 1 | dense | plan | 143.42 | 6.97 | 7.82 | 125.96 | 9.45 | 98.84 | 200.60 |
| 1 | dense | ntfs3 | 86.00 | 11.63 | 7.65 | 70.17 | 6.91 | 31.32 | 32.10 |
| 4 | sparse | grouped | 46.85 | 21.34 | 6.06 | 32.04 | 8.74 | 31.92 | 151.71 |
| 4 | sparse | plan | 47.36 | 21.11 | 6.63 | 31.99 | 8.30 | 32.75 | 138.66 |
| 4 | sparse | ntfs3 | 40.53 | 24.67 | 6.63 | 27.17 | 6.02 | 21.37 | 31.81 |
| 4 | dense | grouped | 68.97 | 14.50 | 6.10 | 51.70 | 13.66 | 46.99 | 189.23 |
| 4 | dense | plan | 57.85 | 17.29 | 6.28 | 42.83 | 9.30 | 43.60 | 216.64 |
| 4 | dense | ntfs3 | 48.88 | 20.46 | 8.51 | 34.31 | 7.47 | 25.24 | 38.43 |

Sparse g1 plan is +5.3% median elapsed and all three paired runs slower; sparse g4 essentially unchanged (+1.1%). Dense g1 median −3.9%, CPU −8.3%; two of three paired faster and the other nearly equal. Dense g4 median −16.1%, two of three paired faster but a third slower (106.46 vs 83.07 ms). Still 18.4% longer g4-dense elapsed than stock, and 66.8% longer g1-dense. Not a universally faster implementation; this is a bounded architecture with evidence that the larger density-dependent benefit is attainable only with additional exact validation transport work. Mount is unoptimized, variable and still far behind stock. Prior #74 exact coherent folio-batch transport/log scan is already a tested approach, so compose it with this schedule separately and shadow it against the scalar exact reader rather than inventing a second mechanism.

Repeated the previously controlled normal write-completion and checked flush EIO tests on this exact plan module (four synthetic sparse/dense cases). All returned EIO from first and repeated fsync and next pwrite, zero acknowledged batches/pages in shutdown, all bytes outside the eight intended DATA pages exact, native records/bitmap/reserve and stock readonly readback unchanged. No crash qualification: failed flush is still not acknowledged merely because completed DATA is present.

Reproduction: stage in a new directory with `stage.py --out ...`, build with exact distro toolchain, run `standard-data-only/compare.py --module /grouped/rust_ntfs.ko --candidate-module /plan/rust_ntfs.ko --census-plan --density sparse dense --trials 3 --fsync-group 1` and repeat g4. Existing `standard-data-grouped/fault.py` reproduces only the ordinary controlled synthetic EIO cases. No host device inputs.
