# Exact equality-only scalar current MFT comparator

**Separate tested opt-in research experiment; no stable overall speed win, do not promote as default.** Starts from the *unchanged* exact joint-best Standard DATA-only control-transport manifest, not the mixed-result bitmap candidate. Same immutable MFT schedule and full static context, exact complete live canonical MFT bytes, both original live native bitmap decodes/reads, exact key, control/log transport, independent target mapping, ordinary DATA completion and checked flush. No bitmap-plan flag, no new authority or normal driver change, no E2/Strict/Witness.

## Reason to test

The dense live census is the largest density-dependent CPU phase, and the previous bitmap-plan experiment did not solve it. Disassembly of the signed Arch Linux 7.3.8 `vmlinux`'s actual `memcmp` shows a loop that compares one 8-byte word and increments pointers/remaining bytes before a loop branch; lexical ordering is unnecessary on this exact equality path. An equality-only 64-byte scalar reduction may reduce instruction and branch cost per current full native group, especially under TCG. Do not equate fewer instructions with a measured write win or extrapolate to every real kernel/CPU.

## Architecture / exact scope

- Original `rntfs_compare_native_block` coherent `sb_bread`, geometry, exact bounds, reference, read-error behavior and release retained in one shared implementation. Generic block comparator, grouped MFT alternative, control and its fallback use mode zero. Only the existing scalar `rntfs_compare_native_extent` in the mounted Standard DATA-only warm census may opt into the new predicate. Both current actual and admitted expected bytes are referenced exactly as before. The scalar original holds a buffer reference under the mount writer lock, not a separate buffer lock; no additional guarantee against arbitrary external raw writers is asserted.
- Exact native groups are at most 4096 bytes; aligned multiples of 64 compare every corresponding 8-byte word using exact fixed-size byte loads. OR of eight XOR differences is zero *iff every corresponding byte is equal*; differing bits cannot cancel. No probabilistic hash, cached equality, omitted tail, SIMD/FPU or changed number/address of actual reads. Every unsuitable size/alignment falls back to original exact memcmp. Initial full typed audit and protected special groups are unchanged.
- Optional independent shadow compares original memcmp to the new result on the same live referenced bytes. Any disagreement fails closed. Two actual negative probes on the first successful eligible group compare first/last changed bytes in a private 64-byte expected copy, confirm old memcmp rejects and the original live/expected segments remain exactly equal. No actual disk write or admitted witness modification; not a power-cut test.
- Distinct counters for actual native equality blocks, exact bytes, fast/fallback, independent shadows and negative probes. Host runner independently decodes original FILE0 mapping pairs and derives full/partial expected byte coverage after excluding exactly the original target/reserve and $Volume primary protected groups. Candidate must verify every expected native group/byte; no metric participates in the admission decision.
- Flags `standard_mft_equality=1`, optional `standard_mft_equality_shadow=1`; reject shadow without equality or grouped-MFT transport mixed with this isolated experiment. Original controls/empty log grouped and MFT scalar in both Road arms. Same module bytes, same flags except this primitive. Shadow not part of timing.
- Complexity remains O(size of MFT) per checked publication. If the requirement is full actual byte scan every time, general size-independent parity with ntfs3 cannot be guaranteed; this only tests the constant cost. Any future mount-owned incremental proof must explicitly establish exclusive-owner authority, generation/invalidation and crash-safe native ownership invariants; no live validation removal in this experiment.

## Actual host tests

Pi GCC 16.1.1: **1,309,136 negative, 2,320 positive** comparisons both normal and ASan+UBSan pass. Each candidate comparison independently matches libc memcmp, tests every byte offset for full and partial native groups and representative unaligned/tail lengths, all 64 combinations of 8-byte pointer alignments, same-bit differences in different words, and both buffers ending on inaccessible guard pages (no widened read past actual length). Tests select and verify exact fallback eligibility. No real device. [Host logs](host-tests.txt), [test](host_test.c), [exact source manifest](staged-sources.json).

Actual cloud x86 host test rebuilt with `-mno-sse -mno-mmx` in the same signed Arch toolchain also passed all 1,309,136 negatives and 2,320 positives. Exact matching Linux 7.3.8 Kbuild with GCC 16.2.1 / Rust 1.100.1 / pahole 1.32, objtool and BTF retained. The candidate module SHA-256 is `d4029d362d31b3a674df820a289e0e3297052d8e7be5e1418eb7f6472e1407e2`. Same inherited objtool warning as exact unchanged baseline, no new reported frame/stack warnings. [Actual disassembly](asm-evidence.txt) proves the compiled loop uses eight scalar memory XORs and OR of their differences, advances exactly 64 bytes, two conditional branches per group instead of the original memcmp word loop, no SIMD/FPU, unchanged memcmp fallback. Local helper reserves no stack frame; comparator mode 64B and finish 144B local reservations, not a proof of total kernel/VFS stack. Stage asserts exact earlier joint source hashes; exactly three files differ (vfs.c, standard_kernel.h, exact_equality.h). No change to Rust parser, witness, mapping, completion or flush. The initial kernel compile caught macro expansion of an attribute spelling; corrected to __noinline__ and re-ran every host test before rebuilding.

## Actual independent shadow, exact coverage and measured results

**12/12 normal independent shadow writers** (g1/g4 sparse/dense, one triple each), all 8 Road runs exact whole-image DATA-only, clean Road reopen; all 12 independently validated through stock RO and host target/bitmap/reserve. In the 4 candidate arms, **23,200 complete current native blocks / 94,535,680 exact MFT bytes** (all eligible fast route, 23,200 independent original memcmp comparisons match), eight actual negative expected-copy probes verify detected mismatch without mutating actual or admitted bytes. [Raw shadow rows](shadow-results.json). Shadow overhead never timed as performance.

**36/36 normal non-shadow measured writer runs** (three rotated trials per g1/g4 sparse/dense). Both Road arms the same exact module SHA, old scalar schedule/bitmaps, batched native log and grouped controls, warm flags differ only in equality-only predicate. Every Road arm 256 DATA pages/1MiB, identical full native census and control coverage, 64/16 checked batches and flushes, exact full-image DATA-only and clean Road reopen; all 36 independent stock RO and host target/reserve/bitmap checks passed. Stock timestamps differ, no equivalent whole-driver claim.

The signed cloud lab from sibling [toolchain manifest](../standard-data-bitmap-plan/toolchain-verified.json) uses QEMU TCG 11.1.4, 2 virtual CPUs, 512MiB, cache=none regular synthetic 128MiB files, no NIC or host storage devices. First g4 cohort was aborted after 6 verified rows: the stock-only read-only validation guest panicked in a kernel interrupt in the boot path before /init. Road module not present in that verification guest. All prior checks intact; no partial cohort rows cherry-picked. [Aborted g4 evidence](aborted-g4.json) retained separately. One complete fresh g4 rerun with the same VM/flags passed 18/18 and is the g4 data below. Strong timing variability in this cloud environment (dense g4 warm baseline 55–117ms, candidate 57–134ms); do not infer small differences across cohorts or real hardware. [Raw matrix](results.json), [strict reproducible score](score.py).

Medians of three runs within each cohort, ms unless noted:

| Group | MFT | Arm | Warm ms | MiB/s | pwrite ms | fsync ms | Drain ms | Guest CPU ms | Census ms | Mount ms |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | sparse | standard | 133.83 | 7.47 | 8.26 | 106.86 | 17.50 | 59.35 | 8.05 | 102.01 |
| 1 | sparse | candidate | 131.40 | 7.61 | 9.65 | 98.39 | 10.97 | 65.50 | 8.37 | 102.71 |
| 1 | sparse | ntfs3 | 114.81 | 8.71 | 9.53 | 96.65 | 7.77 | 35.86 | — | 46.49 |
| 1 | dense | standard | 152.52 | 6.56 | 8.13 | 134.06 | 10.17 | 91.54 | 51.01 | 141.45 |
| 1 | dense | candidate | 166.46 | 6.01 | 9.58 | 145.71 | 11.39 | 99.97 | 47.49 | 205.71 |
| 1 | dense | ntfs3 | 111.82 | 8.94 | 8.88 | 91.49 | 8.05 | 35.87 | — | 39.77 |
| 4 | sparse | standard | 56.35 | 17.75 | 7.66 | 38.53 | 9.32 | 32.08 | 2.49 | 79.18 |
| 4 | sparse | candidate | 58.33 | 17.15 | 7.88 | 40.13 | 10.98 | 36.58 | 3.07 | 98.34 |
| 4 | sparse | ntfs3 | 80.06 | 12.49 | 9.79 | 50.32 | 9.69 | 37.30 | — | 53.34 |
| 4 | dense | standard | 56.29 | 17.77 | 7.75 | 40.07 | 9.55 | 39.87 | 12.10 | 167.34 |
| 4 | dense | candidate | 95.84 | 10.43 | 12.36 | 71.15 | 11.33 | 61.22 | 14.42 | 279.31 |
| 4 | dense | ntfs3 | 61.80 | 16.18 | 9.77 | 43.44 | 7.94 | 31.08 | — | 46.72 |

g1 sparse: compiled warm wins vs baseline 1/3, vs stock 2/3; exact census time wins 1/3
g1 dense: compiled warm wins vs baseline 2/3, vs stock 0/3; exact census time wins 3/3
g4 sparse: compiled warm wins vs baseline 0/3, vs stock 2/3; exact census time wins 0/3
g4 dense: compiled warm wins vs baseline 1/3, vs stock 1/3; exact census time wins 2/3
Total compiled paired warm wins vs baseline 4/12; vs stock 5/12; exact census time wins 6/12.

Dense g1 exact census time improved in all three pairs (67.33→54.77, 51.01→47.49, 45.92→43.15ms; median −6.9%), but warm median was not better. Dense g4 and sparse groups do not establish an overall repeatable win; the exact equality route costs extra per-block instrumentation and coherence/read traversal remains. No new default; retain earlier validated joint-best baseline and all accumulated negative results. Full current native scan remains O(MFT size), disproportionate for fixed DATA-only fsync compared to ntfs3; an incremental authority proof with a genuinely enforced owner/invalidation contract is an architectural question, not justification to omit validation now.

**4/4 ordinary device EIO cases** (sparse/dense × targeted second normal write member or final checked flush) passed. Every first/repeated fsync and next write EIO; zero acknowledged batches/pages/members, only intended DATA pages may differ; all outside bytes/native metadata/reserve/bitmap exact, actual stock RO byte readback succeeds. Before each fault one full exact current MFT proof (17 blocks/66,560 bytes sparse, 273 blocks/1,115,136 bytes dense), all fast, no shadow/negative probes. [Raw fault results](fault-results.json). This is ordinary I/O error/latch evidence, not power-loss recovery or arbitrary outside writer protection.

## Reproduction

```sh
python3 -B research/standard-data-mft-equality/stage.py --out /fresh/mft-equality-src
# Matching Arch kernel Kbuild, BTF and full object inspection.
# Same exact module in both arms, fresh synthetic images in QEMU only:
python3 -B research/standard-data-only/compare.py --module /new.ko --candidate-module /new.ko --joint-best --census-plan --mft-equality-mode shadow --trials 1 --fsync-group 1
# Repeat shadow g4; only on success compiled g1/g4, --trials 3.
# Existing ordinary injected device faults, no actual device:
python3 -B research/standard-data-grouped/fault.py --module /new.ko --validation-log --control-grouped --mft-equality
```
