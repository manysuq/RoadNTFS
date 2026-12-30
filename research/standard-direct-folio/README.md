# Direct borrowed DATA transport experiment (conditional NORMAL only)

Parent `c4b5be857f8f847efac7ba171bf302164162b09e`. See the separate
[large-data profile](../standard-large-data/README.md): 50 verified rows
and independent replication of the 604.928/662.392 ms cache-copy phase
on 16 MiB workloads. That phase includes cache mapping and maintenance,
not merely memcpy. No default or production sink changes. This isolated
stage adds only `standard_direct_folio=1`, requiring the existing third
NORMAL fast opt-in and explicit no-external-raw/metadata-writers mount
contract. No E2, strict-terminal, crash or atomic write claim.

## Coherence proof / limits for the exact Linux 7.3.8 test guest

* Common `standard_publish_locked` remains byte-for-byte unchanged,
  including home/control checks, full initial admission and first native
  census, independent Rust cached actual extent and C scalar physical
  resolution for every page, gate token, exact map, same checked fence,
  checked completion and publication. Only the transport branches after
  `wf_data` validates page alignment, bounds, original `rphys`, independent
  plan and distinct sorted physical offsets. Borrowed full-page sources
  are rechecked with the exact existing inode, mapping, logical bounds,
  WB, uptodate, !dirty, monotone offsets and page-sized folios.
* `rntfs_buffered_writepages` takes the folio ref and sets WB while locked,
  before releasing the file-folio lock. `rntfs_buffered_write_begin` waits
  for WB before mutation; `rntfs_buffered_fill_locked` refuses an in-flight
  source. `typed_buffered_commit` holds the mount writer and checks exact
  member/owner/sequence/map source. `rntfs_buffered_release_batch` ends WB
  and drops all refs ONLY after `standard_publish_locked` returns from the
  original checked `fence()` and publication, success or terminal error.
  mmap/splice and DIO for RoadNTFS are refused; file-size and namespace
  changes are not enabled in Standard. These are the same source
  immutability rules the original sink already relied upon.
* No direct bdev-cache invalidation or dropping of dirty data. Instead
  restrict selection to the **whole** 128 MiB /dev/vda virtio guest bdev,
  one stable opener (the mount's own bdev file), no open partition and no
  partition table entry at all above part0. The bdev file, mapping and
  mapping inode are checked for exact identity. Any additional opener,
  partition, topology mismatch or lock contention conservatively uses the
  original cache-coherent path before any BIO submission. This is not a
  claim that the normal Linux filesystem holder excludes all raw I/O.
* Exact Linux [block/bdev.c](https://github.com/gregkh/linux/blob/v7.3.8/block/bdev.c)
  `bdev_open`, `blkdev_get_whole`, `blkdev_put_whole`, `bdev_release`:
  successful open-count transitions are under disk->open_mutex. Header
  disk_openers explicitly requires that mutex; a part count is not open
  counts, hence separate open_partitions and xa_find(part_tbl,1,...).
  [block/partitions/core.c](https://github.com/gregkh/linux/blob/v7.3.8/block/partitions/core.c):
  add/delete/resize/change all serialize with disk->open_mutex;
  bdev_disk_changed holds it over synchronous partition scan/read. A
  pending claimant cannot start I/O until open completes. Raw file
  mappings keep an open file ref; an active userspace read/mmap necessarily
  prevents the sole-opener selection. Stacked aliases are not admitted
  by this restricted topology/open count. An arbitrary kernel module
  submitting unowned BIOs or physical backing-file mutation is out of
  scope under the existing NORMAL contract and controlled VM.
* All three new locks are TRY acquisitions under mount writer, never
  blocked acquisition in a new order: disk->open_mutex, bdev mapping
  inode i_rwsem exclusively, then mapping invalidate_lock exclusively;
  release reverse order. BIOs and vectors are allocated before these
  locks. On exact
  [block/fops.c](https://github.com/gregkh/linux/blob/v7.3.8/block/fops.c)
  blkdev_read_iter/splice_read take shared inode rwsem for buffered read;
  block/bdev.c set_blocksize takes inode then invalidate_lock, and
  [mm/filemap.c](https://github.com/gregkh/linux/blob/v7.3.8/mm/filemap.c)
  filemap_create_folio/filemap_update_page/fault plus
  [mm/readahead.c](https://github.com/gregkh/linux/blob/v7.3.8/mm/readahead.c)
  read-ahead insert/fill under shared invalidation lock. Raw direct
  opens/aliases are excluded by sole opener. At this stage no reentrant
  lock of a source file folio is taken.
* IMPORTANT: sb_getblk/grow_dev_folio in
  [fs/buffer.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/buffer.c)
  does not take this invalidate_lock; do not assume the VM lock protects
  all FS callers. Road's RW file aops are rntfs_buffered_aops for all
  files; buffered read fill, mount/lookup/dir iteration/native checks,
  write admissions, and Standard synchronous commit all use the same
  mount write_lock for disk access. RO dir-cache and raw xattrs/security
  are disabled on RW; ordinary file mmap/splice are refused. No async
  DATA prefetch worker in this branch. Existing native census ensures
  targets exclusively allocated; metadata/other owners' exact native
  ranges disjoint. Partition scan excluded by disk lock. This is the
  actual selected synthetic Standard branch, not a proof for unrelated
  generic FS code or unsynchronized callers added in future.
* Use filemap_range_has_page on maximal exact sorted physical byte
  ranges inclusive. It sees present folios (including large folio
  xarray entries), ignores only shadow entries. Absence of a cache
  folio also cannot hide a valid orphan BH: exact CONFIG_BUFFER_HEAD=y;
  block/fops.c def_blk_aops -> block_invalidate_folio, mm/truncate.c
  truncate_cleanup_folio invokes folio_invalidate before removing it,
  fs/buffer.c discard_buffer clears b_bdev so lookup_bh_lru cannot match.
  Ordinary cache reclaim try_to_free_buffers/drop_buffers refuses busy
  referenced/dirty/locked BHs, including LRU refs. Existing raw cached
  folio, clean or dirty, causes fallback; no cache invalidation attempted.
  Any unexpected cache appearance after submitting/draining fails
  terminally, never reports success or retries.
* Direct BIOs contain exactly the borrowed, already pinned order-zero
  sources, full pages, same physical spans/REQ_OP_WRITE|REQ_SYNC as the
  coherent sink, checked bio_add_folio and size. Complete ALL spans
  before releasing the new locks/ BIO state. Exact
  [block/blk-core.c](https://github.com/gregkh/linux/blob/v7.3.8/block/blk-core.c)
  submit_bio and
  [drivers/block/virtio_blk.c](https://github.com/gregkh/linux/blob/v7.3.8/drivers/block/virtio_blk.c)
  virtio_queue_rq/virtblk_done completion have no acquisition of the
  three new locks; partition scan itself already does synchronous disk
  reads under open_mutex. The separate endio only records status and
  completes. This lab has no hot unplug, suspend, device mapper, physical
  disk or untrusted other kernel driver; teardown/hotplug is not
  independently qualified. The original source WB refs additionally
  survive the later checked fence. Cache may be filled after successful
  DATA completion (already sees new bytes), which is visibility, not
  durable ACK. The original fence remains immediately afterward.
* `handled` is separate from errno: actual -EAGAIN after submission is
  an error, never a fallback. Only explicit topology/openers/lock/cache
  refusal before any submit clears handled. Allocation/BIO/source/error
  ambiguity fails closed; all submitted BIOs are drained, original
  gate's io_done/fence/publish sequencing and mount error latch unchanged.
  No increase in stack arrays; existing bounded heap work holds all
  spans. Actual compiled rdf_data frame allocates 192 bytes (+saved
  registers/alignment), not an entire kernel-stack call-chain proof.

Exact reviewed source SHA-256 (public v7.3.8 tag; recorded for
reproducibility, not a separate binary chain of trust):
```
97e09bac798ad49a51a0087007c4b5a774d2dd9aeeee0d9eeda9425632255542  block/bdev.c
2dd2849cbfe1325c009a730a5542bf65aabbf77708e45486482281a75dc6bc92  block/blk-core.c
f94d344207f8913473e1bea9c6e5c923b849e35aa8830478d64738e515095  block/fops.c
add355b5a35d09f77daa435e6f281ab6a3ba801d1b19980c8d5e471f05ed5d17  block/partitions/core.c
3fe581896f39b91a232c88e5c6b2f75a450779bd6fcd8192d3ded9af285db785  drivers/block/virtio_blk.c
a7b943a21b7c7b8d6c9f83e794705a59db876bf325371005326557b91ce0c10f  fs/buffer.c
1c8010a36f3b43a82860beb1816b9fa6ff12711ec1cc2716938fccb94a89a9c1  mm/filemap.c
6ee106a2f671e3548a459c26b579013378a9e2ac5fb5e3792f104ba76d1c9900  mm/readahead.c
f82f7d21175d4f1e96e1589108bd88f0621a7d462482e6755c8696395c15361c  mm/truncate.c
```

## Pre-guest evidence

* Same staged source manifest generated independently on Pi and lab:
  `1eace6ce4957c1285e26e878bff230d0859ff539d2e02090568844e1ab89a2e9`.
* 18,432 actual shared range primitive host C checks on each Pi arm64
  and lab x86-64, GCC UBSAN, -Wall -Wextra -Werror: adjacency, gaps,
  maximum 2,048 pages, every 4 KiB alignment offset, last byte bound,
  overflow, duplicate, backwards, malformed bounds.
* Signed lab exact pinned kernel build succeeded; module SHA
  `4b0af90dc6b6e7477aa41f2a59f540c6f7f8799877299779bb5b38dd1e2e44be`.
  No new direct-source or frame-size diagnostics. Existing unrelated
  warnings remain; exact kernel CONFIG_LOCKDEP_SUPPORT but
  CONFIG_PROVE_LOCKING disabled, hence not a dynamic lockdep proof.
* All tests below remain restricted to synthetic regular-file image in
  QEMU. No physical device or current running host kernel access.

## First bounded guest smoke and qualification in progress

One sparse 16MiB workload, 128 x 128KiB ordinary pwrite, fsync per 1MiB:
`attempts=16 selected=16 pages=4096 bios=18 drained=16`, all fallback,
fail and post_fail zero; 16 actual checked flushes, 16 acknowledgements;
whole image equals independent native map plan; native read-only and
Standard reopen both pass, no change on native RO/reopen. One warm
162.249ms direct / 138.762ms contextual native ntfs3 smoke pair, NOT an
adequate performance comparison. Same-stage counterbalanced repetitions
and remaining direct-route errors, raw-cache/opener fallback and refault
qualification are required before drawing a conclusion.

Two test harness corrections (no code/guard change): absence of the
existing fast module opt-in fails earlier in VFS with EOPNOTSUPP (95),
not EINVAL (22). Aligned full-page writes are the existing typed Standard
contract; a 73-byte ordinary pwrite at unaligned offset correctly refused
with EOPNOTSUPP. The new refault test asserts this refusal and unchanged
readback before constructing an explicit full-page replacement; no
expanded write authority is intended. Preserve the failed harness logs
with final evidence.

## Final synthetic qualification, same exact module

* 18,432 shared range checks **each** Pi arm64 and lab x86-64 with UBSAN.
  Exact signed Arch 7.3.8 Kbuild, source manifest and module above;
  no new direct frame diagnostics. No lockdep kernel or physical-device
  runtime claim.
* **12/12** actual sparse/dense admission and data/cache coherence
  cases. No-write admission + invalid fast mount opt-in + missing fast
  module opt-in per density left all 128MiB unchanged. In each density,
  file refault after direct write and repeat (3 actual fill_reads),
  unaligned 73-byte write is refused unchanged, then explicit full page
  replacement correct. Actual held raw O_RDONLY opener caused exactly
  one `openers` fallback; separately a raw buffered read then closed FD
  left pagecache with only the mount opener and caused exactly one
  `cache` fallback. Both used the existing coherent sink, checked
  fsync, raw buffered pread after ACK saw new exact bytes, file refault,
  independent whole-image oracle, native RO + Standard reopen passed.
  Across six data cases: eight direct and four exact fallback batches;
  no postcondition/failure; unchanged metadata. No broad partition,
  hotplug, dynamic lock contention or malicious-kernel qualification.
* **10/10** actual direct-route ordinary EIO cases (write/flush before
  first ACK and after prior qualified ACK, plus read after qualification,
  both densities). All 14 selected direct batches drained; selected
  88 pages. Four injected write errors fail direct completion; four
  injected checked flush errors occur after successful DATA completions
  but never ACK failed group. Later read EIO immediately latches.
  Every failed fsync and next write returns EIO; independent exact
  allowed DATA subset and native RO verify unchanged allocation and
  metadata. Successful prior groups survive. NOT a cut/crash or atomic
  guarantee.
* **13/13** repeated actual cold scalar/wave/shadow admission, deliberate
  scratch-only byte mismatch, incompatible flags, and targeted cold
  MFT read EIO on this same direct-enabled binary. Whole 128MiB image
  unchanged in every case; zero direct submissions/ACKs on admissions.
* Two initial smoke rows plus 72 final matrix rows, 12 coherence,
  10 EIO and 13 cold = **109 verified synthetic rows** overall.
  The two original harness expectation/refusal logs are also retained;
  the module/guards were never changed to satisfy those tests.

## Same-stage counterbalanced performance matrix (72/72)

The coherent/direct arms use the **same compiled module**, flags differ
ONLY by `standard_direct_folio=1`; same cold wave, fixed DATA NORMAL
contract and exact checked guards. Stock is contextual (ordinary native
metadata/timestamps differ). Three rotating triples per density and
workload, same independent raw seed per tested triple, no excluded
outliers. Exact 48 Road whole-image/native/RO/reopen and 24 stock
native/read-only checks; all checked fence/device flush counters. TCG
2 vCPU/512MiB synthetic VM. Warm wall time includes all ordinary pwrite,
application fsync and final drain; cold adds mount. These are aggregate
workloads, not device latency or a physical SSD benchmark.

| Work (bytes / app fsync interval) | Density | Coherent warm ms | Direct warm ms | Stock warm ms | Direct wins vs coherent / stock |
|---|---|---:|---:|---:|---:|
| 16MiB / 1MiB (g8) | sparse | 272.271 | 196.966 | 152.923 | 3/3 / 0/3 |
| 16MiB / 1MiB (g8) | dense | 252.460 | 194.044 | 145.575 | 2/3 / 1/3 |
| 16MiB / 16MiB (g128) | sparse | 229.721 | 139.504 | 90.896 | 3/3 / 0/3 |
| 16MiB / 16MiB (g128) | dense | 216.347 | 133.167 | 91.829 | 3/3 / 0/3 |
| 1MiB / 16KiB (g1) | sparse | 73.014 | 80.706 | 72.024 | 1/3 / 1/3 |
| 1MiB / 16KiB (g1) | dense | 95.216 | 81.964 | 121.140 | 2/3 / 2/3 |
| 1MiB / 64KiB (g4) | sparse | 45.196 | 42.317 | 50.462 | 3/3 / 3/3 |
| 1MiB / 64KiB (g4) | dense | 55.773 | 55.175 | 44.650 | 1/3 / 0/3 |

| Work | Density | Coherent cold ms | Direct cold ms | Stock cold ms | Coherent fsync total ms | Direct fsync total ms |
|---|---|---:|---:|---:|---:|---:|
| g8 | sparse | 358.611 | 297.594 | 195.914 | 170.888 | 57.211 |
| g8 | dense | 340.566 | 284.126 | 184.034 | 153.878 | 62.077 |
| g128 | sparse | 293.891 | 202.180 | 120.416 | 93.219 | 28.812 |
| g128 | dense | 293.586 | 207.370 | 122.512 | 90.058 | 29.103 |
| g1 | sparse | 134.965 | 155.575 | 105.183 | 56.821 | 58.364 |
| g1 | dense | 193.523 | 168.750 | 169.410 | 75.578 | 63.670 |
| g4 | sparse | 112.355 | 109.858 | 82.996 | 28.897 | 26.649 |
| g4 | dense | 168.005 | 177.410 | 77.736 | 34.678 | 33.814 |

All columns are independent medians; phase medians need not sum to
median wall time. Full per-row mount, pwrite, fsync, drain, CPU and
actual block counters in compact JSON, full individual syscall timings
and serial output in archive. Large workload 128 x 128KiB ordinary
writes, small workload 64 x 16KiB nonadjacent/revisit ordinary writes;
no compare across different fsync contracts. All direct rows actual
**588/588 selected and drained, 52,224 pages, 840 BIOs, 588 actual
checked device flushes and gate ACKs**, zero fallback/fail/post_fail.
The g128 one app fsync has two 2,048-page internal batches and two
checked flushes; never claim it was just one hardware flush. No change
to the original source WB refs/fence/publication. No route merely
measured a fake/dry-run or a cache-only acknowledgement.

### Interpretation and decision

* Large fixed DATA warm median **−23.1–39.3%** vs coherent on the same
  module, direct won **11/12** large paired comparisons. The prior
  large cache-copy pathology independently recurred: g128 coherent
  787.47 / 790.00 ms, of which app fsync 652.79 / 655.32 ms, while
  corresponding direct 104.79 / 104.29 ms. All six g128 direct app
  fsync times 28.58–30.10ms without removing either checked flush.
  The isolated dense g8 direct 505.66ms row (pwrite 386.64ms, not this
  removed cache-copy phase) is retained; no selective exclusions.
* Direct is NOT generally faster than ntfs3. Across all 24 paired
  comparison points direct beat coherent 18/24 and stock 7/24. Large
  direct remains ~29–53% slower than stock median. Small sparse g4
  does beat stock all 3 paired warm trials; small g1 sparse is slower
  than coherent and stock, small dense g1 stock has very high variance
  (64.16/121.14/283.18ms), dense g4 near old coherent and stock ahead.
  Do not call this parity. Stock also differs in mount/timestamp
  semantics; no inference to a real NVMe or Windows NTFS.
* Preserve this separate opt-in candidate and reversible old coherent
  route. **Do not promote to default** or characterize as strict/full
  protection. Existing NORMAL no-outside-raw/metadata-writers
  assumption, fixed allocated DATA contract and checked durability
  fences are still exactly what was tested. No power-loss recovery,
  physical-device support or lockdep claim. No superficial threshold
  guess for small groups: mixed evidence. Remaining g128 pwrite
  aggregate CPU/wall overhead is material (direct 90.87–99.32ms
  medians, stock 59.59–61.59ms); direct's current gain principally
  eliminates bdev refs/copy/failing slow path, not all VFS/user-copy
  overhead. Next independently measure Standard cold/warm reads; only
  pursue a bounded synchronous read wave if that profile warrants it.

## Durable artifacts

* `results.json` (237262 bytes), exact Pi/lab SHA-256
  `415a7fee26483b62d18d7fc1c043c733e58e9c28657cdd6336b67dbb2b2cd436`.
* Raw evidence archive `RoadNTFS-107-direct-folio-evidence.tar.zst`
  (218168 bytes), SHA-256
  `df5ba5aa1a53d4e84279b43dd3eb9b9b6f37d4b413799e7e248750e4a1ce37a7`,
  Library ID `libfile_fde3_f-f725ff1b77388191937ee390f71685a4_7fcb90b2e6a8819190102869daee5a3b`.
  Includes all raw serial/syscall data, both earlier harness expectation
  correction logs, Kbuild output, exact stage manifest, signed lab
  manifest and authored harnesses. No private device data.
