# Latest grouped16+single2 no-write read comparison against both Linux native NTFS drivers

Same existing signed 7.3.8 measured module 309454557a9af9911d514d34e7503f6f62943fdac3bd4d3ab0a027a11562b28e, explicit fast conditional NORMAL, grouped16/read wave and exact single-page direct mode2, wide flag off. Same seed and exact source bytes in each trial, native ntfs3 and separate kernel fs/ntfs comparator, controlled ordinary mount/open and read (not a general RW capability claim). All 39/39 actual runs (3 smoke +36 matrix), no writes or flushes at open or measured phases, all complete 128MiB raw images unchanged; exact reads incl deterministic random page order and warm repeat. Three trials per density/workload with counterbalanced 3-arm order; per-call timing excludes exact byte comparison. Cold sequential 128 ×128KiB =16MiB; cold random 256×4KiB =1MiB; then repeat after cache filled. Warm cache measured zero read sectors. Mount/open separately. Median total ms:

| Workload/density | Road cold/warm | ntfs3 cold/warm | ntfs cold/warm |
|--|--:|--:|--:|
| seq/sparse |66.162/24.389|62.900/24.510|92.685/25.201|
| seq/dense |62.686/23.160|89.009/23.970|66.479/23.942|
| random/sparse |68.665/1.815|50.104/1.822|53.577/2.182|
| random/dense |64.303/1.996|50.555/2.021|53.319/1.898|

Road seq cold CPU 51.843/49.985 vs ntfs3 61.482/85.794ms and native ntfs 89.657/61.466; random cold CPU Road13.525/13.597 vs ntfs3 10.298/10.866 and ntfs12.751/12.108. Read per-call medians Road cold seq 0.184/0.179ms for 128KiB, random 0.218/0.223ms for 4KiB; those are not full-workload totals. One actual direct BIO per cold random page; grouped seq 4096 views in32 waves/34 actual BIO, no fallback; exact checked raw identity remains. Warm seq near parity and dense cold seq competitive here; sparse cold seq slightly behind ntfs3, random remains materially slower, and mount/open 56–75ms vs native ~27–30ms. No hardware extrapolation, no default, real disk, E2 or crash-safety claim. Cold sequential Road raw CPU favorable but wall mixed, read request latency distribution and QEMU TCG scheduling differ. Prior main and stable source remain unchanged.

Library raw archive libfile_fde3_f-6da4c7daafa48191a0fe9039ebfeb16b_7fcb90b2e6a8819190102869daee5a3b, SHA 0b149421405f4d56be01336f8c04b681186100d85e298a0459a1e78986059c4c; results SHA a44aa7cb799ae3704acdd310f2594c4dab7f8199a18a7312420e3a044decb573. Includes all raw per-request timings and exact comparator hashes, no exclusions.
