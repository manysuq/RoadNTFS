# Bounded large regular-file run maps

Regular-file inode caches grow from 32 to 256, 1024, then 4096 mapping pairs only on explicit capacity exhaustion. C owns a zeroed allocation (small header plus inline tail array, max ~96 KiB), allocated with kvzalloc, freed with kvfree. A 32 MiB per-superblock budget charges all large cache allocations and releases them on growth retry, failure and eviction. Rust fills the run tail in place with checked logical/physical arithmetic, LCN deltas restarting per extent, and physical overlap refusal. No larger stack array or borrowed pointer is stored. Readonly operations use a borrowed immutable view, binary-search the logical range and support plain/sparse/compressed DATA with attribute-list continuations. MFT, directory-index maps and fixed writer parsing retain their old 32-run stack bounds. Attribute-list metadata size/count limits are unchanged. In a listed-file lookup, the VCN-zero entry supplies size; every extent and mapping is validated before iget publishes the inode. The existing write verifier and plan reject >32 runs explicitly and compare exact used runs, logical coverage, size and initialized size against the re-read live 32-run mapping. Listed/compressed/other unsupported mutation guards are retained.

## Internal C ABI integration

- `rntfs_file_state_size()` still returns the initial cache size (currently ~840 B). New `rntfs_file_state_grow(old_size)` returns the only next permitted size, or zero. `rntfs_cache_file(...,scratch,file_state,file_state_len,resident)` now takes allocation size and returns -E2BIG only for exhausted mapping capacity. C retries as above, translates last exhaustion to -EOPNOTSUPP. The rest of the cache read/direct-map/prefetch/compressed/write FFI signatures are unchanged; all Rust read/write entry points using `file_state` must use `cached_mapping()` instead of a fixed `FileMapping` cast. If integrating with inode resize/refresh, apply the same allocation/retry/free/budget discipline, preserving old inode map until replacement succeeds. The test-only fixed `FileMapping::new()` and metadata/journal constructors remain bounded. `rntfs_file_read` (metadata path) unchanged.
- `RunStorage<T>` generalizes existing `Runs` alias, with `append_encoded()` for supplied storage, `all()` for checked used slice and `from_offset()` for binary search. Generic `FileMapping<T>` and writer verifier/plan signatures accept borrowed runs but guard `MAX_RUNS`. `CachedFile` header does not include raw external pointers. `map_bytes()` and `capacity_for_bytes()` constrain initialization. Both UTF-16 chunk iterators use checked access; kernel object has no undefined panic/bounds symbols.

## Independent native oracle and kernel guest tests

`scripts/large-runs-test.py` uses a stock ntfs3-prepared MFT and native ntfscp payload, reorders only the file's allocated clusters, creates format-correct extension records in native free MFT records, and cross-checks with native ntfscat plus real stock ntfs3. Single-attribute 81, listed 1501, sparse listed 1601 (800 actual holes), and listed exactly 4096 mapping pairs pass full 17,203,200-byte sequential reads, 113 unaligned multi-run reads, mmap and EOF in both drivers. Native ntfscat independently returns SHA256 plain `8f9f51f69c71593f8a2c80e487fa614221fa78ed989a5d196ba421128d77c902` and sparse `087233946d2c345db2d182b6a059f6e477b0a1f183f3571c3f016300e1ad8b89`. Native reads the 4200-run cap case but Rust explicitly refuses EOPNOTSUPP; stale final VCN and overlapping extents fail, and malformed inodes are not published. All RO images SHA unchanged. Separate writable disposable clone with 81 runs: read succeeds, existing writer pwrite refuses EOPNOTSUPP, SHA unchanged.

The prior 512-byte cluster 256 KiB mixed compressed workload now passes at full size; the smaller-fixture workaround is removed. Native ntfscat + stock ordinary data and existing malformed LZNT1/mapping/initialized-tail matrix pass. All 21 host unit tests pass including growth sequence, malformed size/alignment, 4096 run exhaustion and binary range lookup. Existing baseline RO, listed data, bounded RW and both fault injection tests pass. No host module loads or real devices were used.

## Matched fragmentation benchmark harness

`RNTFS_CPUSET=4-5 python scripts/large-runs-test.py --bench-only` creates the 81-run and 4096-run native-verified plain images and measures both drivers in one 2-vCPU QEMU guest. Three repetitions per workload/cache condition, alternating driver mount order. Cold means guest drop_caches (not host cache); warm immediately repeats identical workload. Sequential pread 128KiB, 2048 deterministic random 4KiB reads, mmap touch first/last byte of each page. All checksums and unit counts match; guest images SHA unchanged.

Measured on this isolated compression branch's older synchronous VFS, **not** the main branch's later async read-ahead/packed-cache optimizations. Median ms (Rust / stock ntfs3):

| Runs | Workload | Cold ms | Warm ms |
|---:|---|---:|---:|
|81|seq128K|46.314 / 25.110|5.503 / 5.407|
|81|random4K|312.487 / 247.636|4.550 / 4.295|
|81|mmap page touch|49.449 / 25.809|5.808 / 5.878|
|4096|seq128K|325.699 / 33.127|5.540 / 5.338|
|4096|random4K|180.050 / 859.761|4.419 / 4.498|
|4096|mmap page touch|314.824 / 42.176|5.817 / 5.601|

Highly fragmented cold random read is ~4.78x faster on this fork; cold sequential/mmap markedly slower, consistent with synchronous per-extent I/O. Warm workloads effectively equal. Rerun the same harness on the integrated main implementation before claiming its performance.
