# Witness-S ordinary completion waves (isolated synthetic guest)

The [partial #67 profile](../witness-profile/PRELIMINARY.md) showed real
nontrivial costs for reading old destinations (18–21 ms per 64 writes)
and D publication including the fence (48–56 ms). The latter was an
inclusive counter, not proof the two writes alone consumed that much.
This experiment measures both groups separately from the fence using the
same instrumented module in sequential and wave arms. The existing
#67 exact native proof/census and artifact lifetime improvements remain.

No actual atomic write primitive is available on the baseline virtio guest.
The separate clean-only module **does not claim atomicity** and still
refuses OPEN recovery. The canonical module/production source remains
unchanged. No real disks or fault cases are involved.

## Ordering and ownership unchanged

The four old destination addresses come from the already admitted
ownership plan. Before any DATA write, the wave path checks distinct
aligned bounds, obtains all four coherent buffer references, refuses
dirty/error buffers, submits the four bounded reads, waits every
completion, then copies the complete old units. The writer/mount
serialization and frozen source folios remain in effect. The next
DATA phase uses the same differing-bit vote for each old/new unit.
Shadow compares all four copied old blocks with the original coherent
reader as well as running the #67 artifact shadow checks.

DATA submission and completion still happen first; only when complete
does the code prepare the same canonical decision page. For nonzero D
generations, the wave path builds two independent ordinary 4-KiB guest
BIOs for the existing replica addresses, with all refs and BIOs acquired
before mutation and ascending buffer-lock order. Both submissions are
then issued before waiting on either; all outcomes are collected,
coherent buffer status restored on success, failed buffers invalidated,
and any failure stops publication. Only a successful completion group
can reach the **same one final fence**. H and C publication are unchanged.
The shadow arm verifies both exact D replica bytes after that fence.
Guest BIO boundaries do not prevent lower-layer merging or splitting;
the design's unverified actual atomic-unit precondition remains.

No live MFT comparisons are dropped or replaced by trust in stale memory.
No decision record format, native allocation, or checksum changed.
The change is a bounded completion wave, not a batching of independent
applications' transactions and not a durability guarantee.

## Reproduce

Use the #66/#67 ordinary kernel/toolchain/QEMU prerequisites and separate
fresh build dirs. Build #63 and #66 as in their existing scripts. Build the
separate instrumented module:

```sh
python3 research/witness-transport/wave_stage.py --out "$LAB/wave"
make -C "$RK_SWAP_MODULES/build" M="$LAB/wave" \
    RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" -j2 modules
python3 research/witness-virtual/compare.py --strict "$LAB/base/rust_ntfs.ko" \
    --witness "$LAB/witness/rust_ntfs.ko" --fast-module "$LAB/wave/rust_ntfs.ko" \
    --transport --shadow --trials 1
python3 research/witness-virtual/compare.py --strict "$LAB/base/rust_ntfs.ko" \
    --witness "$LAB/witness/rust_ntfs.ko" --fast-module "$LAB/wave/rust_ntfs.ko" \
    --transport --trials 3
```

Arms: the #66 original witness, the #67 sequential fast path with the
same instrumentation as the wave, the new grouped fast path, stock
ntfs3. Warm counters separately aggregate original/coherent read latency,
vote selection, replica writes before final fence, and time inside all
calls to the unchanged fence helper. Require 256 exact old reads, 256
sequential or 64 wave groups, 64 decisions, expected warm fence count,
full final image oracle and independent native readback. Shadow is a
separate positive functional control, not a timing arm.

The full resumed run, its independent checks and per-trial scorecard are in [RESULTS.md](RESULTS.md). The sanitized per-pair files and final matrix marker were persisted to the Raspberry Pi source checkout and pushed as each pair completed.
