# A real buffered S writer with a 256 KiB reserve

Distinct synthetic kernel format built on the full verified cold reader. A fixed 16 MiB target now uses only 64 reserve slots (256 KiB, 1.5625% of target size) instead of a second 16 MiB file; existing control/journal metadata and working memory are **additional** costs. No allocations at runtime. Both owners are real native NTFS files; selected mappings can interleave and split within either file. Only a fixed, enrolled pair on new private 128 MiB regular QEMU media, never a general production filesystem or native Windows-log claim.

H/D/C keep independent guard, immutable logical decision and native HOME cursor. Each map stores 64 little-endian VCN+1 values; zero denotes a free slot, values are unique, all remaining wire bytes are zero. The physical locations come from the complete native before/after FILEs, the immutable protected owner census, MFT/volume bitmaps and independently validated original anchors; they are not caller pointers. H/D/C use new tags; cold code does not reinterpret an older equal-twin mask as a slot table.

An occupied j exchanges its original R[j] with a target O[v]. A new page edit can use only a slot free in the **prior** state. Released slots must remain unavailable until the new D is durable. Both native runlists are checked in full against the reciprocal map before admission and each real target offset is checked against the fresh parser. Warm range captures, original DATA and D ordering, eager full 16 MiB cold data witness, native fences, close and native dirty guards remain. Capacity failure is not permission to write or invent an allocation. This branch has no fixed-WAL fallback and no repatriation policy.

Ordinary verified split-MFT test: four real 8 KiB fsyncs over two writer sessions and two no-edit cold remounts. Repeated and discontiguous pages move in either direction. A separate independent native FILE encoder and independent physical-page oracle reproduced both complete final FILEs and every physical byte of both extents; H/D/C replicas and the remaining image matched. Both complete files and unchanged bitmap passed ntfscat; stock ntfs3 then read exactly 16 MiB and 256 KiB respectively, without writing the image. No fault qualification for this stacked format. Additional case/benchmark results must be reported separately.

The shared-native-MFT-group case also passed the same four writes, both cold epochs, byte-exact physical/native oracle, and stock ntfs3 RO. A separately generated split pass provided a clean read-only witness after the actual four writable decisions. These are normal transactions, not crash qualification.

A matched lower-concurrency 16×8 KiB comparison ([all six trial records](matched-16x8k.json)) showed a footprint reduction, **not an equivalent throughput win**: median paired Road/ntfs3 duration from pwrite through final close/unmount **2.43×** (2.43, 2.36, 2.93), and from cold mount through final drain **3.33×**. Median writes 304 KiB vs 256 KiB; 38 vs 17 guest-reported flushes; strict cold read 33,320 vs 448 sectors. Host scheduling/TCG make wall clock noisy. Each benchmark checks full known user data, exact expected scratch data for each individual driver (native does not move scratch), unchanged allocation bitmap, identical workload/order of operations. No physical media or performance promise.

Reproduce with the private pinned kernel/QEMU environment and the same timing lock as other runners:

    q=research/ownership-pool-write
    python3 "$q/pool_write_gate.py"
    python3 "$q/pool_write_normal.py" split
    python3 "$q/pool_write_normal.py" shared
    POOL_TIMING_LOCK=/path/to/private/timing.lock python3 "$q/pool_write_bench.py"

The pool codec is the same independently tested implementation from the small-reserve admission prototype; source is duplicated here to keep these sibling private draft branches independently reproducible. Optional POOL_FREEZE_DIR saves an immutable, previously nonexistent synthetic snapshot and manifest only after native closed-state verification. Never run these experimental kernel modules on a host or a real user's filesystem.

## Owned spans as a common interface

The kernel fixture emitter and native postimage validator now share a single compact ownership module, at `compact_ownership.rs`. Its target and scratch span iterators expose the *complete* affine mapping of the two enrolled extents, not a few sampled addresses. The native span verifier accepts a native run split into equivalent smaller runs, checks all emitted clusters against that frozen view, and requires complete logical coverage before returning success. It does not retain an authority guard between calls. This interface cannot interpret arbitrary future formats as the same mapping, nor authorize a second writer that doesn't update the same H/D/C and contents witnesses.

An independent read-only driver decoded the stock-readable CLEAN image after the real #28 kernel writer (`0a45a74dd1eb3a36c6fd94ffdf43e6fd7b2c8de786c320cd23fd608fedc625f0`). It checked both full native FILE mappings and 16,628 overlapping 1–4 page windows across both unequal file sizes; the source hash was unchanged. Four Rust unit tests include independently decoded mapping encodings and full per-page comparisons over 424 deterministic ordinary mapping shapes. This is a factoring and normal-mapping check, not a new speed or durability result.

Ordinary kernel gate with this same module: four actual buffered 8 KiB fsyncs over two writable sessions, each normal native checkpoint and cold reopen, split MFT geometry, exact expected physical and logical target/scratch contents, stable untouched bytes followed by a fresh stock ntfs3 read of both files. This is the unchanged #28 transaction policy using the shared span interface.
