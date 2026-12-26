# Explicit buffered DATA kernel path — first proven integration

Separate checkout from hardened packed v1 `c8f827ec5df89f9ea1611b6c6eee3f47128ce36a`.
Mount option `experimental_redo_buffered` requires existing packed v1 async
flags (4KiB pages, 64-bit vector ABI), mutually excludes strict caller group
policy, synchronous fusion and cross-owner group admission. Strict original
behavior with option absent and v1 disk wire unchanged. Old hardened v1
module recovers committed new-buffered writeback records. No main merge,
real-volume/host install, or production/general NTFS claim.

## Contract / design

Ordinary O_RDWR pwrite returns volatile Linux pagecache acceptance, not
journal durability. A normal crash before an acknowledged fence may lose
uncommitted data. Fsync/syncfs and O_DSYNC/O_SYNC success persist the covered
accepted data through the unchanged full-postimage packed WAL: payload
before cert durable, cert before successful writeback completion; recovery
whole durable epoch old-or-new. A large ordinary (unfenced or in-flight
synchronous) syscall is not promised one all-or-nothing transaction; actual
bounded writeback units are. Complete unacknowledged epoch after ambiguous
marker persistence remains allowed. Final clean unmount fully drains HOME.
Mode restricted to existing fixed allocated initialized plain nonresident
DATA and exact owner/sequence/map; no growth/truncate/append/resident writes,
metadata/timestamps update, mmap, direct I/O or splice. Unsupported
io_uring/asynchronous/nonstandard write flags not qualified. This is not
native NTFS `$LogFile`, or Windows automatic dirty private recovery.

* Admission uses original inode lock + mount serializer, validates exact
  whole request range/RLIMIT/rounded physical plan and once-per-immutable
  inode write ownership; no dirty page produced before proof. Release
  mount lock before `generic_perform_write`; VM dirty accounting and
  throttling (`filemap_dirty_folio`). `write_begin` grabs order-zero folio,
  waits actual existing WB, initializes full logical page from newest
  committed redo overlay, not stale HOME. `write_end` marks only copied
  bytes' page dirty. Reads through generic filemap after mount latch check.
  Folio logical slack zero; raw EOF slack preserved separately at WB.
* `writepages` exclusively owns one initialized mount heap work buffer
  (128KiB data + at most 32 held folios and 8 exact member runs). No inode
  lock at writeback. Iterator under independent mount WB mutex; lock order
  folio -> mount, never mount -> file folio. Copies locked dirty folios,
  takes extra ref, starts writeback then unlocks; no live folio/user pointer
  passed into journal. A writer may wait for immutable old postimage
  completion, then re-dirty; no lost redirty. Contiguous logical pages in
  one member, nonadjacent runs independent; no fabricated gap contents.
  Under mount serializer revalidate each owner/map/plan, old free capacity,
  late raw EOF-slack RMW, then existing `append_cached` or exact disjoint
  vector FFI (one cert). Complete every folio only after cert durable or
  terminal error with mapping/superblock errseq and mount latch. No replay
  from volatile pages and no split retry after uncertain I/O. Iterator
  always runs to NULL on errors and every held ref/writeback bit released.
* `fsync` inode lock excludes original writer then `file_write_and_wait_range`,
  errseq and mount check; `generic_write_sync` only on sync flagged write
  after release inode lock. VFS syncfs writes dirty inodes before sync_fs.
  Unmount calls `sync_filesystem` before closing only WAL worker; no mount
  lock while pagecache sync. Close/cancel worker then full HOME tail drain;
  errors latch and explicitly report recovery required, not successful
  durable fences. Buffered WB errors may discard uncommitted dirty bytes
  (no durability claim), but error is latched and never silently retried.
* Kernel API references: Linux MM writeback iterator and dirty folio
  [documentation](https://docs.kernel.org/core-api/mm-api.html), and
  [VFS address-space / fsync error handling](https://docs.kernel.org/filesystems/vfs.html).
  Actual installed 7.3.8-arch1-1 headers/exports/Kbuild verified. No broad
  cgroup writeback accounting, hardware media failure, or arbitrary mount
  workloads qualified beyond this private mode and tested geometry.

## Actual correctness and binary identity

Final normal module `rust_ntfs.ko`, `tmp/binaries/buffered-normal-final.ko`,
SHA256 `fa9bac9284f4490400ec1aa1907931e7e437c75368bb1c090aa358ccb73a10c5`,
clean Kbuild/MODPOST/BTF `tmp/buffered-restore-kbuild.log`; no delayed
markers. Full pure parser/journal regression `tmp/buffered-pure-full.log`
160 passed +2 historical ignored (Rust source unchanged). Earlier normal
binary SHA `61cc23470ac083a78280c90979a806ed9f2eb83fd6218eb2acfba1d815f124da`
retained `tmp/binaries/buffered-normal.ko`; normal SHA changed after adding
test-only include, hence final normal separately reproved rather than
claiming byte-identical across source change. Initial normal smoke module
`2f8a10308c977c6921968e40dd5cd0d9a1160dd27dd6971c79c6d4068bbee9de`
retained `tmp/binaries/buffered-first-normal.ko`, diagnostic smoke4/4
`tmp/packed-buffered-bench-suite-6wnblhzo` (not qualified timing).

Final normal actual root `tmp/redo-packed-buffered-normal-suite-j7r8d4dr`:
options/growth/truncate/append/direct/mmap/splice/live policy refusals,
close+umount without explicit fsync actually commits 8 runs/24 pages and
native exact, unaligned EOF + crossing real 2 runs/4 pages with raw slack
exact. Source seed 255123-byte file, every unrelated byte unchanged.
Strict opt-out final-module smoke2/2 (`tmp/packed-buffered-bench-suite-fip15vii`)
remains exactly one durable epoch per ordinary write (1040/130), readback
and native clean exact.

Dedicated correctness-only delay module `RNTFS_TEST_PACKED_BUFFERED`,
SHA256 `c68d06914bd5357716addb1a4e92a4c7dedb41833202b55178314400ad9df307`,
`tmp/binaries/buffered-delay-test-only.ko`, clean Kbuild and actual root
`tmp/redo-packed-buffered-delayed-suite-35s4higl`. Logs `tmp/buffered-delayed-test-rerun.log`
and `tmp/buffered-delayed-test-resumed.log`; recheck all preserved successful
fixtures and resume only missing after literal oracle list-vs-tuple and
kernel printk label interleaving corrections. No driver change or omitted
actual coverage after either harness adjustment. No delay timing claims.

* Volatile 8 partial requests accepted, read via independent FD, no
  disk positive WRITE or FF, no cert, raw HOME old; old strict reader
  native recovery old.
* Different-FD fsync and separate syncfs cuts: exact 8 members of three
  full pagecache postimages each, payload+header 200 sectors, cert8 sectors,
  two successful ordered FFs; raw HOME old, independently decoded owner/seq,
  plans, CRCs, data, exact native recovery.
* O_DSYNC buffered write: earlier ordinary patch same page included, later
  accepted disjoint unfenced patch absent in durable bytes. Actual 3-page
  cert 32+8 sectors/two FF, raw HOME old; old reader native exact.
* Actual WB_SYNC_NONE via sync_file_range, immutable captured old page
  while ordinary writer actually encounters folio WB wait (test marker),
  new dirty patch after completion, explicit fsync; two exact postimages
  and certs [16,8,16,8] sectors/four FF, latest recovery no lost redirty.
* Actual payload WRITE EIO before marker no FF/record => OLD; marker WRITE
  EIO after payload FF0 => OLD; postmarker FF−5 with whole valid unacked
  cert => NEW. Ordinary writes accepted first, final fsync EIO, subsequent
  cached read/new ordinary write/fsync/syncfs all latch EIO.
* Actual HOME and alternate tail WRITE EIO after successful original
  fsync, exact retained durable cert and allowed old/new HOME blocks, all
  previously fenced bytes native recover. Warm failed cert flush same-device
  reopen guard FF succeeds before any positive HOME write, recovery exact.
* All cold cut/fault recovery controls use pinned existing older strict v1
  module SHA231d05ce… in separate private guest, not a new format reader.
  Peer literal independent raw/trace verifier `roadntfs-redo-review`
  commit50f17cb independently PASS, including exact outside-log raw bytes.

The diagnostic hot smoke accepted 1040 small/partial ordinary calls as one
WB epoch, 130×128KiB serial hot ordinary calls as one 32-page epoch, multi
owner two epochs. Real pagecache coalescing, not artificially buffered API
benchmark on the strict mode. Qualification follows separately with same
normal module SHA; do not treat diagnostic smoke as performance parity.
