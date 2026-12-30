# Separate bounded synchronous Standard read-ahead wave

Parent `bb7e9d3f522a74782c1f77e4bdf45020755ce408`:
[measured existing Standard](../standard-read-profile/README.md) cold
sequential 16MiB medians 824.933/976.396ms vs stock 65.637/95.743ms,
equal device sectors, 4096 synchronous file page fills, warm comparable
(~25–31ms). This is separate research stage, no default change, same
fixed synthetic NORMAL mount contract, no new write authority.
`standard_read_wave=1` requires explicit fast module and matching mount
opt-in; old aops untouched. Optional direct DATA writer is unchanged.

## Exact source-level safety/equivalence

* Exact public [Linux 7.3.8 mm/readahead.c read_pages](https://github.com/gregkh/linux/blob/v7.3.8/mm/readahead.c)
  already iterates all selected, locked folios and calls
  `aops->read_folio` if `aops->readahead` absent (as original Standard).
  This is why the current cold timed read takes thousands of synchronous
  waits despite generic VM read-ahead. We add a distinct aops only on
  the enrolled target on the extra opt-in; its write_begin/write_end,
  writepages, dirty_folio and demanded read_folio are exactly the old
  pointers. Neither the VFS-selected page range nor existing default or
  other file behavior changes. Single-folio request loops old scalar
  without allocating the wave. No asynchronous physical read survives
  the mount writer lock.
* Exact pinned kernel header include/linux/pagemap.h
  `__readahead_folio`/ `readahead_folio`: reference acquired during
  VFS allocation is put by readahead_folio, returns still locked mapping
  folio; doc requires caller unlock after I/O. We take an additional
  folio_get while locked and attached, collect max32 in heap workspace
  BEFORE mount lock. No new file folio locks acquired under mount lock.
  Standard fixed target cannot resize/remove mappings; VFS pagecache
  reclaim/truncation waits for folio lock. On all completions unlock
  once and put explicit ref; pre-submit fallback invokes original
  read_folio (which unlocks) then puts explicit ref. Whole VFS list is
  consumed, no widening or skipping. Workspace allocation failure
  executes original scalar loop; no source buffers share a lifetime
  across calls.
* Same lock order as `rntfs_buffered_fill_locked` (locked new file
  folio -> mount writer), now max32 pages under one mount writer
  acquisition. Existing Standard writer obtains file WB refs before
  writer lock and never acquires file folio locks under it; it waits
  actual completions and checked fence before releasing. No mmap/splice/
  DIO/resize/namespace write path added. New clean file pages must be
  locked, mapping exact, order-zero size, !dirty, !WB, !uptodate, logical
  range full and monotone, no duplicate physical pages. Read can run
  with no typed_pin yet on admitted synthetic mount, or exact same
  typed_pin; no need to issue a writable session certificate/token.
  Require same initial native census and typed_map identity, no
  pending/layout/redo/journal/epoch mutation and terminal-error checks.
  Each selected logical page independently resolves exact C enrolled
  `rphys`, Rust `standard_session_cached_piece` live allocation,
  PLUS independent ordinary Rust `rntfs_map_direct_span` verifies fully
  initialized, within one non-sparse run, explicit volume bounds.
  Shared read_plan independently checks alignment, exact full logical/
  physical limits, monotone logical and distinct physical offsets.
  Never read gap/rounded-out ranges.
* Why raw READ is equivalent here: original `rntfs_buffered_fill_locked`
  for this full initialized target uses `rntfs_cached_read` ->
  `FileMapping.read_mode` -> `runs.read_mode` with bulk=true, then
  `rntfs_read_disk_bulk` calls synchronous `bdev_rw_virt(REQ_OP_READ)`
  for aligned full pages to kmalloc scratch. The new route checks the
  existing scratch alignment and !vmalloc predicate, exact whole
  synthetic virtio bdev topology and per-page contiguous allocation, so
  the old read would choose bulk (not a bdev buffer-head fallback).
  Previous coherent/optional direct writes use the same mount writer and
  complete DATA and checked fence before unlock; clean completed bdev
  cache contains same disk bytes. The existing conditional NORMAL
  no-outside-raw/metadata-writers assumption remains; arbitrary outside
  writers are not supported. No raw cache write/invalidation or new
  bdev-cache bypass of a different logical read here, only destination
  is direct locked file folio instead of original exclusive scratch.
  Same full page coverage; no EOF zero-tail/partial copied prefix path
  intercepted (original scalar demanded fill unchanged).
* Heap-bounded max32 refs and preconstructed read BIOs. Each exact
  physically contiguous span, `REQ_OP_READ|REQ_SYNC`, bio_add_folio
  checks exact byte count. Shared `ew_endio` only saves status and
  completes. Wait all before mark any file folio uptodate/unlock.
  The generic read_pages owns an outer block plug; exact
  [block/blk-core.c blk_start_plug](https://github.com/gregkh/linux/blob/v7.3.8/block/blk-core.c)
  documents queued IO is automatically flushed when the task blocks to
  avoid precisely this deadlock; nested start/finish and synchronous
  waits don't create a callback or lifetime beyond read-ahead.
* Allocation/vector or shape ineligibility beforehand can use original
  scalar path (no BIO submitted). Exact map/source inconsistency is
  terminal, not a fallback. Once submitted, drain all actual completions;
  real read I/O errors use existing `standard_fast_note_io_error`,
  terminal latch and mapping_set_error under writer, no retry via
  alternate raw transport. All new wave folios stay not-uptodate on
  any failed span. Subsequent demanded fallback read_folio sees the
  same terminal latch before physical I/O. Original generic read_pages
  already requested the same pages; an ordinary EIO could formerly
  stop subsequent individual reads earlier, while a bounded wave must
  drain the already-submitted read-only spans. No DATA state is
  published by reads; this is conservative visibility, not identical
  count of issued read requests during a failure. No partial data
  from failed wave may become uptodate. Recheck source mapping/folio
  flags after all completions before any success mark.

## Pre-guest evidence

* Shared bounded plan host C UBSAN with -Wall -Wextra -Werror, **8790
  checks each** Pi arm64 and lab x86-64: all 4095 bad alignments for
  both logical and physical, every plan size 1–32, exact maximum last
  page, overflow, logical overlap and each prior physical duplicate,
  contiguous grouping, reverse/gapped physical order, exact coverage.
* Independent Pi/cloud staged-source manifest SHA-256
  `bffb703364c70e44d611e84928850d638f309414840a265c914c461571830359`.
  Only separate vfs/standard_kernel stage injection and read_plan.h/
  read_wave.h; original direct/coherent write transports, standard
  publish, source batch refs and checked fence byte-for-byte unchanged.
* The exact source review links above are the same v7.3.8 public
  mm/readahead.c and block/blk-core.c hashes recorded under
  [direct-folio evidence](../standard-direct-folio/README.md); the
  pinned header/kernel configuration is the verified signed Arch build.
  Only this isolated synthetic virtio fixed target is a candidate.
  No real device, lockdep dynamic proving, hotplug/suspend/power-cut,
  strict terminal ownership or crash-recovery claim.

Next: bounded QEMU byte-read smoke (actual wave count, physical
sectors, exact image unchanged), actual EIO after cold admission and
qualified writer, read-wave option refusal, refault/concurrent
disjoint read+write with checked fences, then same-module scalar/wave/
stock matched cold/warm seq and random. No performance claim before
the actual matrix.

## First real smoke (bounded qualification in progress)

Exact signed Arch 7.3.8 Kbuild succeeded on same previous verified lab.
Module SHA-256 `f92efb1dfe0107cdcef33eb64725dfa6d651bb880c1e2f9ea1815dba87176733`;
no new source/frame warning. Actual srw_read_locked assembly allocates
224 bytes (+register saves/alignment), not a whole external kernel
call-chain or lockdep proof.

One sparse 16MiB sequence (128 x 128KiB ordinary pread) exact bytes,
whole image unchanged, 0 DATA publications; actual 128 selected and
128 drained waves, 4096 pages, 130 read BIOs, max32, zero scalar
fallback/bad/alloc, exactly 32768 cold physical sectors and no warm
sectors. Cold wall 113.210ms (process CPU66.267ms) / warm26.134ms,
stock contextual in this one smoke pair cold131.332ms / warm33.783ms.
Previously measured scalar cold 824.933/976.396ms is separate historical
baseline, NOT a new same-stage comparative measurement. Actual
correctness controls and full 3-arm same-compiled stage comparison
pending, no default promotion.

## Final exact qualification and comparisons

* **14/14** actual admission/coherence cases in sparse and dense:
  six no-write flag/admission cases (proper explicit mode, missing mount
  opt-in rejected EINVAL22, missing existing fast module opt-in rejected
  EOPNOTSUPP95), whole image unchanged; two refault-only and two
  concurrent disjoint ordinary file IO cases with direct writer active;
  plus four explicit readonly raw-cache/opener coherent write fallback
  refault cases. In each refault-only density: eight acknowledged
  128KiB direct write groups (256 pages), then drop file cache and read
  exactly 256 pages in eight actual max32 read waves. Concurrent
  child repeated exact disjoint reads while parent writes and checked
  fsync; app intervals overlapped 76.345/79.712 ms sparse/dense, actual
  24 read waves / 768 correct pages each, eight write ACKs, no fallback
  or errors. No overlapping-page atomicity claim. Extra raw tests held
  a readonly raw opener (exactly one `openers` direct write fallback)
  vs closed it leaving raw pagecache (exactly one `cache` fallback),
  seven other direct writer batches; raw buffered reads after checked
  ACK saw new bytes, then eight full refault read waves (256 pages)
  exact. Every write case independent whole-image oracle, native RO,
  Standard reopen (zero additional DATA/state), unchanged metadata.
  Source hash/module unchanged between base ten and extra four cases.
* **12/12** actual ordinary EIO controls: original direct write and
  checked flush faults before/after qualification repeated (8 cases,
  zero read-wave activity). Four actual target read-wave EIO, before
  any writer and after one acknowledged direct group, sparse/dense:
  selected exactly one 4-page wave and one READ BIO, all drained,
  fail1/no fallback/extra ACK. read, fsync and next write all EIO.
  Cold read-fault whole 128MiB unchanged, no map/ACK/write; prior
  successfully acknowledged DATA only changed in qualified case,
  independent allowed subset and native RO verify. No false retry.
* **13/13** repeated actual cold scalar/wave/shadow admission,
  invalid options, deliberate scratch-only negative and cold targeted
  MFT read EIO with read-wave flag, all 128MiB images unchanged and
  zero actual read-wave requests during successful admission. One stale
  previous DIRECT_SUMMARY tag in the initial test harness corrected
  to READ_WAVE; raw failed harness log retained, no module/source/guard
  change. All correctness counts reflect final verified runs.
* Total actual synthetic rows: 14+12+13 controls, 2 initial smoke,
  36 matched = **77/77** final verified rows. Host shared plan tests
  8790 each architecture; no host-device run or hidden fallback.

## Same-stage 36/36 read matrix

Same compiled module for scalar and wave arms, only extra
`standard_read_wave=1` differs; native stock contextual. Three rotating
matched triples per density and workload, identical fresh seed/guest
within group; both cold and warm phases, no data writes. All images
in every arm unchanged, exact independent full byte verification, no
Road map/ACK issued, same native target/reserve/bitmap. No excluded
outliers. Aggregate read wall (no mount/byte comparison included):

| Workload / density | Scalar cold ms | Wave cold ms | Stock cold ms | Scalar warm ms | Wave warm ms | Stock warm ms |
|---|---:|---:|---:|---:|---:|---:|
| 16MiB seq / sparse | 1100.673 | 117.140 | 95.033 | 28.870 | 26.960 | 25.834 |
| 16MiB seq / dense | 1005.198 | 164.429 | 79.840 | 28.338 | 26.928 | 30.844 |
| 1MiB random / sparse | 112.830 | 83.028 | 61.098 | 2.709 | 2.262 | 2.094 |
| 1MiB random / dense | 78.398 | 95.938 | 55.714 | 1.985 | 2.674 | 2.181 |

| Seq density | Scalar cold process CPU ms | Wave cold process CPU ms | Stock cold process CPU ms | Scalar/Wave/Stock mount+open ms |
|---|---:|---:|---:|---|
| sparse | 184.659 | 66.282 | 90.635 | 73.054 / 65.815 / 31.388 |
| dense | 186.835 | 112.499 | 78.040 | 95.252 / 79.629 / 33.619 |

Every seq run read 32768 cold physical sectors and 4096 file fills
(unchanged logical bytes). All six wave seq rows actually submit 128
waves /4096 pages /130 BIO, max32, drained, zero fallback/fail. Actual
**768 waves, 24,576 pages, 780 BIOs** over six sequential candidates;
all six random candidates have **zero wave submissions and 1536
aggregate ordinary scalar singleton pages**. Cold random 2048 sectors
in all modes. Every warm phase zero device sectors, timed phases no
writes/flushes. Stock comparison is contextual same workload, not
claim of native device speed on real disks. QEMU TCG 2vCPU/512MiB.

* Sequential cold **9.40× / 6.11×** faster than the same compiled
  scalar path (−89.4% / −83.6%, 6/6 paired wins); stock still faster
  in 6/6 matched seq rows. Sparse 117.14 vs95.03ms (23.3% greater wall),
  dense 164.43 vs79.84ms (2.06×). The dense 274.59ms candidate outlier
  (222.79ms process CPU) is retained. The initial single smoke pair
  where native was slower does not establish parity. Random rows had
  NO read waves, hence the apparent differences are not evidence of
  batching improvement; ordinary scalar singleton path exactly retained.
  Warm reads already generic cache path, no new speed claim there.
* Current sparse seq residual wall vs CPU ~51ms, dense ~52ms, while
  native process CPU almost equals wall, supporting NEXT comparison
  of bounded 32/64/128 waves without loosening source/map guards,
  expanding VFS range, changing default, or introducing async requests
  surviving mount lock. Check lock-hold/concurrency and actual EIO;
  don't infer a larger window helps before same-stage paired evidence.
  Only pursue affine exact map planning if post-window profile supports
  per-page CPU cost. Keep this explicit opt-in as separately qualified
  synthetic NORMAL, NOT default or broad/strict crash protection.

## Durable artifacts

* `results.json` 99352 bytes Pi/lab exact SHA-256
  `35c0b0aab65f3f2e3b9a4fbb63579fb4c114c13763c04c061176c527a456f16b`.
* Raw `RoadNTFS-107-read-wave-evidence.tar.zst` 154409 bytes,
  SHA-256 `5abf022ee89b22a4ff8954f07dda795d3874ca1e035befb862c25e37d5aabcf5`,
  Library ID `libfile_fde3_f-db417c649ed88191804ec0ce7a3ff539_7fcb90b2e6a8819190102869daee5a3b`.
  Complete serial/per-call timing, source/fixture, manifests, Kbuild
  and earlier corrected test-harness log. No private device data.
