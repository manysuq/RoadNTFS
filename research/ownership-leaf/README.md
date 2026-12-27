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

## Optional CLEAN writable mode: verify the existing 4 KiB page before use

`leaf_demand_rw=1` on this private experimental guest is a different integrity policy, not just tuning. It requires the selected CLEAN H, DATA decision D and native checkpoint C to agree, stable clean guards, the real two native file maps and owner bitmap, and the same previously published indexed CRC data. The ordinary startup flush is retained. It restores the checked cursor, owner map, secure ordering state and leaf-index base. The strict mode remains the default; a dirty candidate, unknown mount contents or ambiguous state is not silently accepted as a fast mount. Do not mix it with an independent F writer which does not update the same index.

In this mode an untouched committed data page is **not** pre-checked at mount. A cold buffered fill verifies the whole 4 KiB page before placing any bytes in the folio. Before replacing a page the common S publisher rereads the previously durable physical DATA, checks it against its logical CRC and only then may write the new version. This also covers a full user overwrite which never needed the old folio. Partial dirty reads preserve ordinary VFS visibility; the staged/verified predecessor never clobbers a user's dirty cached prefix. This limited private mode does not enable direct I/O, splice or mmap.

Ordinary QEMU acceptance used the same kernel for both policies: three CLEAN index opens (epochs 0,32,70) each read **584 sectors = 292 KiB**, rather than a full 16 MiB DATA scan. An unaligned 23-byte read spanning two cold pages read 16 further sectors (8 KiB). Two sessions of 70 real 8 KiB fsyncs rechecked all 140 replacement predecessors, including a partial-then-full first write with a pre-fsync read. One actual auxiliary leaf bank folded. On the third open a full read verified all 4096 target pages. Independent raw native FILEs, slot decisions/CRC index, full logical files, bitmap/bystanders, and fresh stock ntfs3 all passed. A final fresh default-strict mount then reverified **all 4096** committed target DATA pages, returning the same target without modifying the image. No new fault qualification or general mountability claim.

    python3 research/ownership-leaf/leaf_clean_rw.py
    python3 research/ownership-leaf/leaf_clean_latin.py

The second executable is a 3×3 Latin cold/open/write/fsync/unmount benchmark with the exact same synthetic input and old contents for strict, on-touch and stock ntfs3 and separate full expected scratch byte values. LEAF_TIMING_LOCK must serialize it with all other timing samples.

[All nine ordinary matched trials](clean-rw-latin.json): 16 pairs of distant page writes, 8 KiB per fsync, 128 KiB of user data, fresh cold mount and final unmount. Median mount+open: **strict 1,011.6 ms, on-touch 96.5 ms, ntfs3 43.9 ms**. Mount sector reads: **33,352 / 584 / 448** (512 B per sector). On-touch needed 64 more sectors during warm work to verify previously untouched predecessors; the rest of the 32 rechecks hit the cache. Both S arms issued 304 KiB writes and 38 flushes during warm work through final drain; native issued 248–256 KiB and 17 flushes. Warm-through-close medians: **145.1 / 114.9 / 48.6 ms**. Median paired on-touch/strict warm ratio 0.901 (one pair was slower); on-touch/ntfs3 **2.516**. Cold mount-through-final-drain: median **1,155.8 / 210.3 / 92.4 ms**; on-touch/strict paired ratio **0.172**, on-touch/ntfs3 **2.440**. Cold work clearly shrank with the changed validation policy; do not infer native write parity or universal recovery. Host TCG regular files, not hardware.
