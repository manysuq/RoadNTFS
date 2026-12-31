# Direct g1 exact-shadow: distinct phase-only diagnostic

Projection consumes exact qualified V5 staged manifest `b3f80d12aa9841f7014b9d8c30ab9c9bb52c2ba3c2c718933098ff05c2c51f87`. Changes only add phase timing counters and summary to C VFS/direct header; checks, original Rust, parent BIO hook, ownership, ordinary pwrite/fsync contract, cache exclusion, exact native pre/post proofs and actual flush unchanged. No altered default/old writer or strict/crash claim. Exact diagnostic manifest `1d0bd34f0f1d618b964f2ac2841be9818b9cad3fc7697e79b52f5afb784ce2ac`, module `d0c6869d09d6849e86241c2be2c320e0095aee323733d530ec8b02f346faf45d`. Same actual guest pwrite and checked fsync g1 workloads from the matched qualification benchmark, same independent complete RAW/native oracle, one independent diagnostic row per density/workload, **not included in matched performance result**.

4/4 exact synthetic rows. All native pre/post hits 512 for sequential and 1024 random per row; zero full fallback. 768 checked explicit ACK, all parent callbacks completed. Timers are cumulative **wall**, not CPU. Full includes home/census/control; these are nested and not added again. Iomap includes GUP, lower submit/wait and core completion; flush separate actual checked blkdev call; map and device/cache phases measured separately. Residual includes syscall/lock/user timing differences, not assignable to pure CPU copy. All original byte equality still performed, exact scalar shadows enabled.

| Density/workload | work ms | full native % | home % | census % | control % | map % | iomap % | flush % | residual % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| sparse sequential |355.64|71.66|5.88|15.27|49.93|1.45|12.96|11.75|1.19|
| sparse random |684.35|74.19|6.33|15.78|51.55|0.29|11.36|12.64|1.01|
| dense sequential |880.43|83.91|2.65|60.01|20.91|0.57|7.12|7.13|0.79|
| dense random |1758.47|86.19|2.75|61.96|21.12|0.13|6.05|6.52|0.83|

Actual full native proof is the bottleneck, not direct physical mapping or BIO callback tracking. Sparse native control dominates due to repeated exact region comparisons and shadow, dense MFT census dominates. Any architecture candidate must address both, not claim changing transport alone reaches stock. Next: separate live-native shadow capture/decode of current exact FILE groups, structural extent equality vs admitted native basis and per-request independent mapping, preserve all V5 full checks in that diagnostic; then distinct opt-in ordinary-NORMAL group lease only after this actual live proof qualifies (full group-start and pre/post fence, per-request exact live home/control/native mapping, bounded touched bitmap, checked drain/flush, no new ACK after error). No stale evidence, native metadata changes or production promotion. Compare identical pwrite and fsync cadence; different group counts are not a performance win by themselves.

Durable raw phase evidence `direct-g1-phase-evidence.tar.zst`: SHA-256 `1a2fdac39b47203d6656538f976e5e247e4c271bfe95770ebc3bc98295245f43`; Library ID `libfile_fde3_f-44043e9f08748191bb56d965a7beef0c_7fcb90b2e6a8819190102869daee5a3b`. This link-only addition came after archiving.
