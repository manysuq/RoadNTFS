# Exact equality-only scalar current MFT comparator

**Separate opt-in research candidate, initially host-tested only.** Starts from the *unchanged* exact joint-best Standard DATA-only control-transport manifest, not the mixed-result bitmap candidate. Same immutable MFT schedule and full static context, exact complete live canonical MFT bytes, both original live native bitmap decodes/reads, exact key, control/log transport, independent target mapping, ordinary DATA completion and checked flush. No bitmap-plan flag, no new authority or normal driver change, no E2/Strict/Witness.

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

Pending actual Kbuild, machine-code inspection, independent shadow run, matched normal writer matrix and controlled EIO. Use the already restored signed Arch lab recorded in sibling bitmap-plan [toolchain manifest](../standard-data-bitmap-plan/toolchain-verified.json). Stage asserts exact earlier joint source hashes; exactly three files differ (vfs.c, standard_kernel.h, exact_equality.h). No change to Rust parser, witness, mapping, completion or flush.

```sh
python3 -B research/standard-data-mft-equality/stage.py --out /fresh/mft-equality-src
# Matching Arch kernel Kbuild, BTF and full object inspection.
# Same exact module in both arms, fresh synthetic images in QEMU only:
python3 -B research/standard-data-only/compare.py --module /new.ko --candidate-module /new.ko --joint-best --census-plan --mft-equality-mode shadow --trials 1 --fsync-group 1
# Repeat shadow g4; only on success compiled g1/g4, --trials 3.
# Existing ordinary injected device faults, no actual device:
python3 -B research/standard-data-grouped/fault.py --module /new.ko --validation-log --control-grouped --mft-equality
```
