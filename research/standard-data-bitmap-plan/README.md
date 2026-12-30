# Compiled admitted bitmap/key proof for fixed Standard DATA-only

**Verified research experiment; mixed/negative overall performance, not recommended as the default.** The previous verified joint-best checkpoint is `6f4fa932f1c3bc68176cfc254bb6e5037cf907dd` (draft #107). Its independent log + control transport, scalar MFT comparison, checked durable publication and native raw-image validation remain the baseline. This stage uses the identical audited input source manifest and only opts into a separate warm proof.

The earlier phase profile found full current canonical MFT census to be the dominant dense write CPU cost; sparse includes real I/O/fence cost. Whole-census exact equality is still required. A bitmap locator plan does **not** solve that whole bottleneck; it removes repeated deterministic record 0/6 native decode and duplicate serialization of the complete static witness key after equality. No claim that this is enough to match ntfs3.

## Architecture / conditions

1. Initial native admission still fully captures canonical MFT records, reads both actual allocation bitmap prefixes, independently validates all protected allocations against every live native owner, and constructs the entire exact context/key and existing physical MFT schedule. Only after full typed ownership/alias audit succeeds, a 64-byte immutable in-memory plan contains version, volume size, both exact prefix lengths and the four originally validated physical locator/allocation words. It has no disk format, issuer, new writable authority or cached bitmap contents. Both existing census areas grow by 64 bytes.
2. On each Standard publication, the entire current static serialized context must match the admitted context; the existing full current canonical MFT byte comparison must succeed, including the actual protected guard/home groups. Only then substitute the deterministic re-decode of equal native FILE 0/6 bytes. The exact saved complete key's locator window is independently checked against the plan, and geometry, alignment, overflow, volume bounds and non-overlap are checked before either read. Both prefix reads still use the original coherent scalar disk reader and original lengths. A single validated contiguous initialized nonresident run at logical offset zero was required by the old native decoder, so these are the same physical-offset reads.
3. Reconstruct the *entire* old final key from the already reproduced static serialization by replacing only its checked 32-byte zero locator window with those same four words. Compare the entire key and both current actual prefixes to the admitted witness, byte for byte. Any failure propagates; Standard warm misses already could not publish an alternate authority and this route fails instead of redundant recapture. EIO is not retried as success. No stale key, hash, sampling, epoch or skipped actual comparison.
4. Shadow mode runs the independent old `census_bitmaps` native decode, both exact actual reads and entire old `census_key` serialization into disposable scratch after the new proof. Requires exact locator, both prefix and entire key equality. Any disagreement fails closed. Shadow is not a timing arm.
5. The opt-in flags are `standard_bitmap_plan=1` and optionally `standard_bitmap_shadow=1`, restricted to the existing Standard DATA-only lab, census mode 2 and its mount-owned workspace. Other modes keep original behavior. No metadata or on-disk layout changes, no E2/Strict/Witness authority, no normal-driver default change, no altered flush/completion/publication, no external writer or crash recovery claim.

## Actual host evidence (Pi, Rust 1.90.0)

- Stage asserts all exact original cumulative control candidate source hashes and changes exactly four existing source files plus the new pure Rust bitmap helper. [Staged source manifest](staged-sources.json) names the precise base and candidate bytes. A complete staged Rust parser compiled into a host object (opt-level 2, panic=abort); this is **not** Kbuild/objtool/BTF or a module load.
- Six helper unit tests pass: exact two current physical reads and final whole key vs legacy serialization, first and second EIO with no retry, altered plan and admitted-key locator words (including valid in-volume replacements) refusal before callbacks, malformed geometry/overlap/bounds, static key window integrity; and sector-aligned native BPB end without rounding up to the device-cluster boundary.
- [Actual warm-path test model](host_verify.rs) exercises the real staged `census_snapshot` with private in-memory native FILE 0/6 records (valid update-sequence records, nonresident mapping pairs), a directly constructed admitted witness and independent Vec-backed coherent read/compare doubles. Legacy, compiled and shadow routes match exact complete key, current bitmap prefixes and verified MFT bytes. Current MFT/bitmap/context mutations, substituted aligned in-volume plan locator, first/second short-read EIO all fail; saved witness is unchanged. This tests deterministic warm equivalence/failures, *not* full native initial admission, actual device I/O, kernel concurrency or crash consistency.
- Entire relevant Rust swap/census module test subset: **22/22 passed** (including above and original plan/map/codec tests; 171 filtered). Reproduce with `python3 -B host_verify.py --rustc /path/to/rustc`. The two old test-only calls to `WindowMap::parse` are stale after the prior staging chain added a tail selector; the reproduction adapter adds explicit `false` in a disposable host-test copy only. No staged production source is changed by the adapter. An exploratory *baseline* all-parser host suite (same signature adapter, no external fixtures supplied) reported 172 pass, 12 failures, 2 ignored; not represented as a clean whole-parser test run. See [host test log](host-tests.txt).

## Real VM regression found during first shadow gate

The restored Arch 7.3.8 / Rust 1.100.1 / GCC 16.2.1 / QEMU 11.1.4 Kbuild produced a valid module with BTF; the exact unchanged baseline has the same inherited objtool warning (core slice copy into journal function), no new reported frame/stack warnings. First sparse baseline successfully passed its full image oracle, independent stock RO byte read and clean Road reopen. But the first compiled/shadow arm refused mount EUCLEAN. The BPB of the 128MiB native synthetic fixture specifies 262143 sectors × 512B = 134217216 bytes (not 4096 aligned). The plan originally over-constrained the *native bound* to cluster alignment even though the original native Geometry accepts sector alignment. That was a refusal before any write, not a correctness improvement and not a comparable timing pair.

The sector-bound correction accepts exactly this native 512-aligned geometry, keeps both actual allocation addresses/lengths aligned to 4096 and checks their exclusive ends against the unchanged native byte bound, never rounded up to the device size. Tests explicitly reject a final cluster that fits the backing device but crosses the BPB native bound and model the same non-cluster-aligned volume. Require a fresh full shadow gate and benchmark after rebuilding; no measurements from failed pair are used.

## Reproduced actual Kbuild, independent shadow, and matched measurements

The cloud environment had been reset. Restored a non-root isolated Arch root using the signed 2026/12/07 archive package database, all 149 dependencies independently checked against the authenticated current Arch public keyring and their exact SHA-256, plus the separately authenticated exact 7.3.8 kernel and headers. [Toolchain manifest](toolchain-verified.json) records the public signer fingerprints, package hashes and exact module hashes. GCC 16.2.1, Rust 1.100.1, pahole 1.32, objtool and BTF retained. The corrected module SHA-256 is `855d6a5c799302bed35905c40ce6f65ab197bffb56afe9d119fd2f2559de3a66`; exact unchanged baseline rebuilt alongside it has the same inherited single objtool warning (core slice copy into journal function). No new frame/stack warnings; local Rust census_snapshot fixed stack reservation increases 312→504 bytes plus the same saved registers, while compiled warm hits avoid the old typed_bitmap native decoding call (local reservation 1688 bytes plus saved registers). These local reservations are **not** a total kernel/VFS stack bound.

QEMU TCG 11.1.4 (new host, not the previous 10.0.13 test environment), 2 virtual CPUs, 512MiB, virtio-blk regular synthetic 128MiB files, cache=none. Every guest has no NIC, no host devices. Never compare absolute timings with the previous cloud host as if this were the same timed environment.

**12/12 actual independent shadow writer runs** (g1/g4, sparse/dense, one triple each): all 8 Road runs exact whole-image DATA-only, clean Road reopen; all 12 independently validated through stock RO and host target/bitmap/reserve. In the 4 compiled shadow arms, 64+64+16+16=160 actual independent old native bitmap reads/key recomputations match. Separate shadow counters prove matching current prefixes and key coverage; no shadow timing used in measured matrix. [Raw shadow rows](shadow-results.json).

**36/36 actual normal writer runs**: three rotations per g1/g4 sparse/dense, identical seed clones within every cohort. Both Road arms the exact same corrected module SHA, independently timed; same scalar MFT + batched log + grouped control flags, varying **only** compiled bitmap plan flag; all shadows/probes disabled. Every Road arm 256 pages/1MiB DATA, exact full-image DATA-only, identical complete census/control coverage, checked batches/flushes and successful clean reopen; all 36 stock RO and host target/reserve/bitmap checks passed. Stock timestamps differ, no equivalent whole-driver claim. [Raw matrix](results.json), strict [reproducible score script](score.py).

Medians of three runs within each cohort, ms unless noted:

| Group | MFT | Arm | Warm ms | MiB/s | pwrite ms | fsync ms | Drain ms | Guest CPU ms | Census ms | Mount ms |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | sparse | standard | 110.57 | 9.04 | 11.07 | 89.90 | 11.25 | 55.78 | 8.28 | 75.67 |
| 1 | sparse | candidate | 102.66 | 9.74 | 8.68 | 84.36 | 9.96 | 51.34 | 6.89 | 86.86 |
| 1 | sparse | ntfs3 | 100.05 | 9.99 | 9.05 | 83.69 | 6.61 | 32.13 | — | 42.55 |
| 1 | dense | standard | 136.30 | 7.34 | 7.70 | 118.20 | 9.27 | 88.15 | 46.56 | 128.21 |
| 1 | dense | candidate | 139.35 | 7.18 | 7.95 | 120.96 | 9.64 | 92.54 | 49.58 | 151.55 |
| 1 | dense | ntfs3 | 85.31 | 11.72 | 8.87 | 69.21 | 6.74 | 34.58 | — | 35.88 |
| 4 | sparse | standard | 45.18 | 22.13 | 6.07 | 28.65 | 9.06 | 29.41 | 2.18 | 67.47 |
| 4 | sparse | candidate | 46.80 | 21.37 | 6.16 | 31.43 | 9.49 | 31.26 | 2.18 | 72.80 |
| 4 | sparse | ntfs3 | 41.84 | 23.90 | 7.07 | 28.31 | 6.07 | 23.39 | — | 33.66 |
| 4 | dense | standard | 61.96 | 16.14 | 7.56 | 44.74 | 9.20 | 45.09 | 13.50 | 129.32 |
| 4 | dense | candidate | 72.01 | 13.89 | 7.38 | 55.40 | 9.66 | 49.57 | 15.27 | 158.49 |
| 4 | dense | ntfs3 | 47.65 | 20.99 | 7.46 | 33.20 | 6.85 | 24.54 | — | 41.04 |

g1 sparse: compiled warm wins vs baseline 3/3, vs stock 1/3; exact census time wins 3/3
g1 dense: compiled warm wins vs baseline 1/3, vs stock 0/3; exact census time wins 1/3
g4 sparse: compiled warm wins vs baseline 1/3, vs stock 1/3; exact census time wins 1/3
g4 dense: compiled warm wins vs baseline 0/3, vs stock 1/3; exact census time wins 0/3
Total compiled paired warm wins vs baseline 5/12; vs stock 3/12; exact census time wins 5/12.

Only sparse g1 is a repeatable improvement in this small matrix (all three paired Road wins, warm −7.2%, census −16.8%; still not parity with stock). Dense g1 median +2.2% slower, sparse g4 +3.6% slower, dense g4 +16.2% slower. The complete exact MFT comparison is still the dominant dense CPU burden; removing two repeated decoded locator reads does not remove that cost. No blanket speed claim and no promotion of the compiled bitmap flag. The best existing joint path remains the comparison baseline. The next separately isolated CPU hypothesis is a full exact page equality reduction (not a hash) against the same coherent referenced native bytes: disassembly of this exact kernel's memcmp does one 8-byte comparison and loop per word, even on equal pages. A bounded unrolled scalar equality-only primitive could reduce loop instruction cost; require independent memcmp shadow, every-byte negative and bounds tests, preserved reference/failure semantics and same full live coverage. It would only reduce the constant of the O(MFT size) cost, not eliminate it. No such alternative is enabled or claimed tested here.

**4/4 ordinary device EIO cases** (sparse/dense × targeted second normal write member or final checked flush) also passed. All first/repeated fsync and next write return EIO, summary rc=-5 with zero acknowledged batches/pages/members. Every case performs one complete prior exact bitmap/key and census proof, with 4106/4234 live bitmap bytes for sparse/dense, no shadow. Only intended DATA pages may differ; all outside bytes/native metadata/reserve/bitmap exact, actual stock RO byte readback succeeds. [Raw fault results](fault-results.json). This is ordinary I/O error/latch evidence, not power-loss recovery or arbitrary external writer protection.

## Reproduction on a fresh isolated cloud lab

Restore signed, matching kernel headers/compiler and isolated QEMU fixture tooling. Stage output:

```sh
python3 -B research/standard-data-bitmap-plan/stage.py --out /fresh/staged-src
python3 -B research/standard-data-bitmap-plan/host_verify.py --rustc /path/to/rustc
```

After actual Kbuild, compare identical module bytes with the same previously verified joint-best scalar MFT + log/control grouped flags in both Road arms. A shadow triple per density/group must pass before timing. Then the `--bitmap-mode compiled` option, both sparse/dense, g1/g4, three rotated trials (36 runs total) on freshly cloned equal seeds. The runner continues to require the exact counters, checked flush/completions, original full-image DATA-only oracle and clean native and Road reopen. Fault runner `--validation-log --control-grouped --bitmap-plan` preserves previous controlled normal I/O EIO tests. No mode or counter replaces the native/raw validation.

All writer tests remain synthetic regular images in QEMU; no real user disks. The restored VM host is a new environment: do not compare absolute elapsed times directly to the previous machine unless its configuration is verified identical. Report actual paired baseline/candidate/stock timings, CPU, mount, tails, EIO and denominators separately, and whether the compiled path actually helps before considering promotion.
