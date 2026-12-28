# Witness-S, clean virtual experiment

**This is not a storage guarantee or a mode for user volumes.** It is a
separately built, opt-in measurement on the registered #63 synthetic
128-MiB fixture, on a no-network QEMU guest with a newly created raw file
and ordinary virtio-blk writes. The canonical module and normal mount path
are unchanged. The public design is [conditional one-group
publication](https://github.com/manysuq/RoadNTFS/blob/739f23f3b9a16c93ef52cbadc9e2fd718313dafd/research/registered-sf/CONDITIONAL-ONE-GROUP.md).

The experiment answers whether collecting a 4-KiB differing-bit
certificate and avoiding the intermediate fence saves **time**, not just
a counted flush. The driver admits exactly four full, borrowed pages
on the registered adaptive S path. Holding the write lock and pinned
immutable folios, it reads the destination before any DATA change, records
EQ or the first differing bit and its new value, submits a guest BIO per
4-KiB DATA unit and waits for completion. Two ordinary D writes precede
the shared final fence. There is no REQ_ATOMIC. Completions, guest I/O
boundaries, CRCs, 4-KiB physical topology, and a clean experiment do not
prove that interrupted host writes are indivisible.

D uses a distinct nonzero-generation magic, four 32-bit votes and the first
logical index. For a differing unit the stored number is
`2 * bit_index + new_bit` (least-significant bit first); EQ is 65536,
outside the 0–65535 non-equal range. The independent host-only certificate tests
include the last possible differing bit in each direction and EQ.
The checked existing descriptor binds the session cookie,
generation, predecessor, masks/layouts, checksum and whole content view.
Three replicated D banks rotate at control pages 4/5, 6/7, 12/13; H, C and
enrollment stay put. Slot index and generation bind the bank position.
There is no interrupted selector, no recovery implementation and no repair
claim. OPEN always refuses in the isolated module. Closed reopen checks
the latest votes plus the existing exact registry/parser/audit checks; an
EQ vote by itself is not a checksum. The current virtio guest must **not**
use Witness as a durable mode. A future real backend would need positive
end-to-end old-or-new guarantees for the primitive **actually used** at
each admitted unit, including decisions and metadata. No qualified support
means strict remains in place, not a silent fallback to a weaker standard
metadata-only contract. A separate weaker mode would require explicit choice.
The timed #63 comparator here is specifically the existing *two-phase
ownership-exchange S route*, not a measurement of every strict redo path.
For the distinction between ordinary cache flushing and untorn-write support:
[Linux cache control](https://docs.kernel.org/block/writeback_cache_control.html)
and [Linux atomic writes](https://docs.kernel.org/filesystems/ext4/atomic_writes.html).


## Reproduce the normal-path comparison

Use an unprivileged user, the matching isolated #63 kernel/toolchain
(Arch 7.3.8-arch1-1 headers/modules, Arch Rust 1.100.1, gcc 14.2 for C),
QEMU, ntfs-3g utilities, a static C compiler and zstd. Set
`RK_SWAP_MODULES`, `RK_SWAP_RUSTC`, `RK_SWAP_PAHOLE`, `POOL_TIMING_LOCK`
as in the [#63 matrix](../registered-sf/S-LAYOUT-RESULTS.md); optional
`RK_SWAP_BIOS` and `RK_SWAP_QEMU_L` select firmware. Use new build dirs.

```sh
python3 research/registered-sf/stage.py --out "$LAB/base"
python3 research/witness-virtual/stage.py --out "$LAB/witness"
for stage in base witness; do
    make -C "$RK_SWAP_MODULES/build" M="$LAB/$stage" \
      RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" -j2 modules
done
python3 research/witness-virtual/check.py
python3 research/witness-virtual/compare.py --strict "$LAB/base/rust_ntfs.ko" \
    --witness "$LAB/witness/rust_ntfs.ko" --trials 3 > clean.log
python3 research/witness-virtual/summary.py clean.log
```

All four arms use identical initial disk bytes per density, the same writer
and high-entropy 64 × 16-KiB revisit sequence with fsync after each overwrite:
unaltered #63 adaptive S, isolated Witness with one fence, identical Witness
with the intermediate fence reinstated, stock ntfs3. Across trials arm order
rotates. Warm time is the application's writes/fsyncs **through close and
unmount**; cold also includes mount/open. Deltas come from guest diskstats
at the same boundaries, not manual multiplication by fsync calls.
Every Road arm compares the whole final 128-MiB image to a host model
(including D bytes computed from independently reconstructed disk blocks).
Every arm verifies the two logical streams, bitmap, timestamps, and an
independent read-only boot with the native ntfs3 driver. Both Witness arms
also remount with the Witness reader and must leave the entire image
unchanged. No interrupted-run or failure scenario is part of this test.

Related work: [OptFS (2013)](https://research.cs.wisc.edu/adsl/Publications/optfs-sosp13.pdf),
[ext4/JBD2](https://docs.kernel.org/filesystems/ext4/journal.html) and
[TFFS (2005)](https://www.usenix.org/legacy/events/usenix05/tech/general/full_papers/gal/gal_html/index.html)
motivate separating ordering and durable commits. No novelty or priority claim.
