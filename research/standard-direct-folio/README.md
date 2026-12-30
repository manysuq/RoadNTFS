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
