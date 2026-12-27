# Durable sparse checksum index and a separate verified-on-read contract

**Two explicitly different integrity policies**, only on freshly generated regular images in private QEMU. No new public mount option, no claim of native Windows log interop, no crash or device-fault qualification for this stacked format.

1. **Strict writable S branch** stacks a new index format on the superseded-checkpoint driver. The selected D record contains bounded, sorted sparse page-CRC assignments plus the active bank/CRC for each of four 4 KiB leaves. Before fsync, write the changed DATA to its already verified complement. When more than 128 CRC changes would be inline, fold the fullest leaf into its inactive 4 KiB clone and stage it with DATA under the existing DATA fence. The pair of complete D records and its existing second fence then select the new logical pages and index together. Install the new RAM index only after D completes. The index lives in eight preallocated pages of the existing control FILE; no allocator, external pointer or additional fence. Every strict cold mount STILL reads all 16 MiB and compares every entry of the native-selected DATA checksum table with the independently reconstructed index.
2. **Immutable demand reader**, separate RO driver fixture, reads one 4 KiB index header + four leaves, constructs and checks the ordered table, then reads and CRC-checks each page **before copying bytes from that very buffer**. An unread corrupt page would be noticed only on a later read or explicit full scrub. This differs from strict eager verification; the lower I/O is not a free performance comparison. No writable mmap/splice/direct-I/O contract. Its initial fixture uses an ordinary native index file with fixed identities; its 172 KiB opening cost does not include the writable profile’s H/D/C.

3. **Same-image strict-writer → CLEAN demand-RO handoff:** one module first performs the 70 real strict fsyncs, checkpoints and closes the native image. An explicit read-only mode then validates the same on-disk H/D/C, both selected replicas, both native guard copies, clean state, canonical native mapping, global owner census/bitmap, selected leaves and sparse D overlay. It performs no repair and never writes. The regular read path hashes the just-read mapped 4 KiB before copying any requested bytes. Strict RW mounts keep the original eager contract. No writable demand mode.

## Normal ordinary evidence

* A real kernel writer acknowledged **70 consecutive two-page fsyncs** across two writer sessions. There was exactly one real leaf fold, at epoch 65. The third, no-edit cold mount issued zero writes and verified the complete 4,096-page target as before. Checked both D replicas/leaf banks vs the independent host model; all native target/reserve bytes, volume bitmap, unrelated physical bytes and stock ntfs3 RO compare matched.
* In two fresh immutable RO guests, actual device mount reads were **344 × 512 B = 172 KiB**, including ordinary filesystem metadata (20 KiB specifically for the selected index). A cross-page pread plus a truncated final pread and EOF checked four real pages with **32 extra sectors**. A separate complete file read plus the same operations checked 4,100 pages, 32,800 extra sectors. Zero mount writes, and the image remained byte-identical.
* Host-only five 192-publication traces are in [normal-results.json](normal-results.json). The repeated pair and hot-16 needed no extra leaf writes; the moving disjoint pairs needed two and the uniform pairs six. These are counts, not guest or hardware latencies.

* The same-image gate on the genuine writer CLOSED snapshot required **584 × 512 B = 292 KiB** to open in each of two new read-only guests; 4 verified pages = 32 extra sectors, and 4,100 verified pages = 32,800 extra sectors. Both complete-target and selected read results matched independent truth, including unaligned/end-of-file cases. Zero writes and exact unchanged image on both mounts. This facility is not an implicit waiver of a dirty/mixed image and has not been qualified for power failures.

The native H/C/D ownership guard, slot/map authority, dirty guard, old full-table witness and native HOME order are not removed. The two fixed native extents still need real ownership validation. Any separate F DATA writer sharing future decisions must publish the same logical checksum update. CRCs here are ordinary integrity checks, not adversarial authentication.

Reproduce with repository's pinned private guest environment:

    python3 research/ownership-leaf/leaf_index.py
    python3 research/ownership-leaf/leaf_native.py
    python3 research/ownership-leaf/leaf_warm_gate.py
    python3 research/ownership-leaf/leaf_warm_normal.py
    python3 research/ownership-leaf/leaf_shared.py

Optional LEAF_TIMING_LOCK serializes normal guest runs with other measurements. No path for external media is accepted.
