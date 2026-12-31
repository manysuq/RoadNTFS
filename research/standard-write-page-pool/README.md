# Bounded order-0 write page allocation experiment

Separate stage derived from exact `b4721a5` read-window source. The diagnostic in `44b257a` measured ordinary pagecache acquisition at 45–65 ms of 79–102 ms `generic_perform_write` in 16MiB tests. That interval includes lookup, allocation, insertion and lock; this experiment changes only allocation for cache misses, NOT VFS copying, dirty tagging, checked flush, or persistence authority.

## Scope and proof
Explicit `standard_write_pool_pages=8|32` requires existing opt-in NORMAL Standard contract + direct sink. Default zero. Existing enrollment, map/source identity checks, mount writer, pin, fixed 4K full-page write validation, generic VFS iteration, write_end short-copy repair, per-4K WB metadata, coherent fallback, error latch, checked DATA completion/fence and native raw oracles remain. This is a fixed allocated DATA synthetic-only optimization, not strict/mediated recovery and not a production large-folio implementation.

- Only the existing single synchronized target writer (exclusive inode i_rwsem, already checked admission) establishes an owner/task/range. No allocation under the mount writer; pool is embedded bounded descriptors, not stack growth or DMA scratch. The current write_begin must match its exact owner and requested full aligned 4K inside preflight range. Existing cache hits use the same `__filemap_get_folio` lookup/lock/access flags as `filemap_grab_folio` with CREAT removed; original WB wait and read/modify occur afterward. Partial requests, unsupported policy, allocation/insert failure or race fall back to original API. No new read-ahead or cache insertion beyond actual requested index.
- Single possible/online NUMA node only, default task memory policy, no cpuset page spread, order-0 mapping, no special NOFAIL/MEMALLOC allocation policy. Recheck on each grab and release unconsumed pages if policy unsupported. No promise for arbitrary NUMA machines. Optional bulk allocation preserves mapping GFP flags other than removing direct reclaim, adds NOWARN, respects original memalloc_nofs context, and never strips accounting or memory-init flags. Empty optional allocation falls back to original blocking allocation; a short positive batch retains its valid prefix and can refill later. Kernel bulk return contract with initially NULL array gives contiguous populated prefix and one ref per order-0 page. It uses standard page preparation/refcount hooks, including memory initialization; no direct physical allocation or skipping zeroing.
- Fresh pages stay unbound until an actual write_begin uses one. Set referenced bit just as original cold grab. `filemap_add_folio` charges memcg, takes folio lock, inserts exact xarray index and accounts LRU/workingset; failure uncharges/unlocks, caller drops its reference and uses original path. With EEXIST original retry sees the competing cache page. Success hands exactly one locked caller ref to unchanged write_begin/end. The original source consumes no backing page until successful user copy; preallocated leftovers are never exposed or dirty. Every ordinary generic return (including partial/EFAULT, fatal signal, ENOMEM) releases all still-unbound refs before inode unlock; per-call bound 32 pages/128KiB, no persistent async work.
- Temporary synthetic probes: `probe=1` models empty optional allocator return, not real OOM; `probe=2` uses real ordinary filemap insertion at the selected index before candidate insertion while retaining a ref, forcing actual EEXIST and original lookup fallback. They do not alter file payload. Probe off in every timed arm; no user or host device.
- No added I/O path; source proof uses signed v7.3.8 headers and upstream pinned Linux source. `filemap_grab_folio`, `__filemap_get_folio_mpol`, `filemap_add_folio`, `generic_perform_write`, and allocator return/hooks are documented in [mm/filemap.c](https://raw.githubusercontent.com/gregkh/linux/v7.3.8/mm/filemap.c), [mm/page_alloc.c](https://raw.githubusercontent.com/gregkh/linux/v7.3.8/mm/page_alloc.c), [mm/mempolicy.c](https://raw.githubusercontent.com/gregkh/linux/v7.3.8/mm/mempolicy.c), and verified exports in exact signed kernel Module.symvers. Runtime test on synthetic architecture only; no claim about general real-world reclaim/NUMA/pressure or power failure.

The pool is a measured candidate, not promotion to default; if paired performance does not improve, leave the original direct writer as preferred. Larger mutable folios require separate source/reference and per-block dirty/refill/checked fence design and cannot be enabled by merely switching allocation order.

## Results: no promotion

Exact stage generated independently Pi/cloud SHA256 `0d82bc0b44d0001b165bf47fdb8858d07b428099046bf23e12c7fdee01bd9d82`; signed Arch 7.3.8 Kbuild module SHA256 `a4ab2d17412524a6aafbaf435ae61599ba018925bc7c16abf598d71d599125ce` (same existing compiler/objtool warnings, no new stack-frame error). 82/82 actual synthetic verified rows: smoke 2, balanced matrix 48 (3 repetitions for each density/g8/g128, direct/pool8/pool32/stock), controlled fallback 4, qualification 18, real ordinary EIO 10. 348 successful DATA checked acknowledgements across Road rows, including previously acknowledged batches in fault tests. Failed/unknown batches are not acknowledged. Native stock is contextual; same workload/app fsync boundaries, but its metadata/guarantees differ.

Warm median ms (source pwrite + fsync + drain), 16MiB 128×128KiB:

| Workload | direct | pool8 | pool32 | ntfs3 |
|---|---:|---:|---:|---:|
| sparse g128 | 123.85 | 140.47 | 147.74 | 95.40 |
| dense g128 | 142.99 | 114.67 | 158.58 | 112.75 |
| sparse g8 | 151.03 | 153.94 | 196.42 | 120.42 |
| dense g8 | 149.88 | 122.40 | 164.26 | 120.05 |

Corresponding sum of pwrite syscall medians:

| Workload | direct | pool8 | pool32 | ntfs3 |
|---|---:|---:|---:|---:|
| sparse g128 | 74.85 | 96.02 | 101.05 | 59.14 |
| dense g128 | 100.13 | 70.52 | 111.10 | 73.23 |
| sparse g8 | 97.22 | 94.53 | 142.40 | 65.88 |
| dense g8 | 95.03 | 67.43 | 100.76 | 66.52 |

Pool8 wins 6/12 warm pairs; pool32 3/12; stock wins all 12 against original direct. Dense pool8 medians are encouraging but not causal proof: bystander-record density should not define a memory-allocation policy, and repeated sparse performance regresses. Reject blanket promotion; default and preferred direct route unchanged. The two pool modes perform actual bounded allocation (normal rows 4096 selected 4KiB pages, all allocation refs accounted). The matrix keeps actual checked fence counts and independent DATA native/RO/readback/reopen. Compact results also retain separate mount, drain, fsync, CPU/log timings and per-call aggregate statistics. Full per-call arrays remain in raw evidence archive.

Both densities actual empty probe had 4096 fallback calls and zero optional allocated/inserted pages; collision probe had 4096 real EEXISTs, all 4096 allocated refs released, exact raw/native/RO/reopen and no new authority. Neither is real kernel OOM. Additional qualification: rejected invalid pool size/probe/no direct/no normal opt-ins before any write; read-only admission unchanged. Actual guard-page user-copy returns 8320 bytes (2×4096+128) on both, exact old suffix and untouched fourth block, 3 selected acknowledged blocks, one unused ref released; actual fully inaccessible user pointer EFAULT returns -1/14, 0 DATA ACK, whole image unchanged, 3 unused refs released. Warm second overwrite uses 32 existing cache hits and no second allocation pool, both checked writes exact. Explicit task MPOL_BIND on node 0 falls back entirely to original path, verified exact. Actual targeted blkdebug write/flush before/after qualification and read EIO after qualified batch = 10/10; no unexpected sectors/payload or failure ACK, all refs drained by existing paths. No power cut or generalized NUMA/pressure test.

Compact `results.json` SHA256 `c8bb80365fdbd4be4e190c7e4135191f466065f73679df6c289d4739ac1221ab`. Raw evidence archive SHA256 `1f1e9b4cae1c6d5d73ea091bdc89eea96bd7e379a7cc4aea258fd595946a9b61`, 153140 bytes. Next deeper candidate: order-0 source-view refactor and bounded logical subpage/owner planner, then separately prove larger mutable folios before ever enabling them.
