# Window exchange: a real 1 MiB fsync decision

This is a distinct, lab-only DATA-COW / metadata-redo family, not a DATA-WAL. It exchanges a contiguous logical target window with the same-length prefix of the **current** scratch map. The exchange is constructed from canonical affine segments, not a per-page assignment table or a kernel-stack array proportional to the reserve. The independent durable-successor check locates the one changed target interval and requires the entire new target and entire new scratch to equal its exact recomputation. Both real native FILE records, allocation/ownership, complete DATA checksums and durable publication are still checked. Native run/FILE byte capacity remains finite. An interval is not a promise of general arbitrary workload support.

A single module with a native preallocated 1 MiB scratch and 16 MiB target supports either a maximum 64-page or 256-page durability decision without changing the volume image. Buffer capture also ends at a gap; adjacent 128 KiB **syscalls** need not correspond to separate durability decisions. Whole-window transfer means the full 1 MiB can be one preallocated DATA ownership change, under the same ordered durability edges; older 256 KiB-reserve work physically could not do that. Using a 1 MiB reserve costs 768 KiB extra vs the earlier 256 KiB reserve (6.25% of target vs 1.56%). The whole file is not made atomic by this.

The differential host model compares every owner’s page, canonical wire roundtrip, prior-to-next relation, and native segment capacity with literal permutations. 8,608 forward/reverse operations over sizes 1/32/64/256 and six edge/hot operations fit; a varied ordinary trace fit 13 of 300, and the other 287 correctly exceeded the finite run table (no silent skipping in any benchmark).

On the first normal kernel fixture, 16 actual 128 KiB writes / two fsync calls: maxima 64 and 256 produced respectively 8 and 2 actual D records, with precise native target/scratch maps and all native bytes, bitmap and subsequent clean stock mounts. Block flushes dropped from 22 to 10 on the same initial image. See [the complete normal observation](ordinary-window.json). One timing round does not establish a performance ratio. No new crash qualification, no input raw-device option.

## Whole target, with intermediate fsync paid

One full 16 MiB sequential replacement, 128 actual 128 KiB buffered writes and 16 fsync acknowledgements (one per 1 MiB); three Latin-order rounds per mode with freshly cloned seeds. Every timed call succeeded. All bytes of the clean native target and driver-specific scratch, native ownership, bitmap and subsequent stock read were checked. Warm spans first pwrite through final clean unmount; cold additionally includes strict private admission with full preexisting DATA scan, so distinguish it from streaming throughput. Times are QEMU TCG, not hardware.

| Per-decision maximum | warm elapsed by paired round (ms) | warm MiB/s by round | cold elapsed (ms) | actual disk writes KiB / flushes |
|---|---|---|---|---|
| 1 MiB (16 D) | 1210, 359, 568 | 13.2, 44.6, 28.2 | 1699, 723, 1109 | 16560 / 38 |
| 256 KiB (64 D) | 812, 1166, 698 | 19.7, 13.7, 22.9 | 1759, 1746, 1083 | 16960 / 136 |
| Stock ntfs3 | 453, 286, 327 | 35.3, 56.0, 49.0 | 582, 336, 383 | 16512 / 17 |

1 MiB/stock paired warm elapsed **2.672/1.256/1.738×**. Against the 256 KiB limit on the same scratch and module: 1.491/0.308/0.814×. Physical bytes are close to native on this exact sequential profile; actual latency is not at parity. Do not equate this narrow DATA contract with all stock metadata semantics. [Nine guests, all syscalls and stage/counter records](full-16m-latin.json).

In a separate positive gap check, each of two 1 MiB userspace fsync groups contains four separated adjacent pairs. Both maximum settings correctly selected eight 64-page contiguous decisions total, not a fictitious 1 MiB extent through untouched DATA. [Three complete positive handoffs](ordinary-gaps.json).
