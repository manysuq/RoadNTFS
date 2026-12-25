# Night work checkpoints (VM-only)

- 7f8eeb4: real read-only module, full `$I30` lookup/readdir, UpCase, sparse
  and fragmented reads, initial QEMU benchmark/reproduction.
- 1803d34: separately opt-in fully initialized allocated existing-data
  overwrite, ownership/bitmap audit, raw image proof, write-failure latch.
- 4b2ea4f: partial byte writes, direct folio BIO and 512 KiB per-file
  readahead, concurrent writer test, failed-prefix exact recovery semantics.
  `make test`, `make bench`, `make rw-test` all passed.

- Sparse allocated-range and final partial block overwrite complete:
  real VM rw-test, stock remount, full raw proof across complex/sparse/tail
  volumes plus fault injection. Hole allocation/growth safely refused.

- Custom data-only undo journal: 15/15 unit tests, real commit and
  repeated QEMU abrupt-cut recovery/fault injections, exact whole-volume
  verification and independent stock ntfs3 remount. Normal RO/RW regression
  green. Not native NTFS $LogFile.

- Resident same-length metadata overwrite: v2 dirty-marker transaction,
  real exact MFT/USA independent oracle and five actual QEMU fault phases
  plus interrupted undo/recovery; PREPARED rollback, COMMITTED finalize,
  stock NTFS3 remount verified. 18 Rust tests + RO/RW/data journal suites
  green. No kernel panic references in parser.o.

- Bounded empty resident CREATE: free initialized MFT slot/bitmap and
  resident I30 insertion, old+new journal recovery reconstructs exact
  operation. Real native NTFS3 remount, five metadata cuts + interrupted
  rollback, exact raw proof, 22 unit tests + previous VM suites green.

- Integrated async BIO, immutable RO directory cache, MFT prefetch, ASCII
  fast path, actual 64KiB folios: same-guest cold seq 40.68/80.42ms
  (~2x stock ntfs3), all real readstress/fault/unload suite passed.
- Integrated LZNT1, bounded split DATA attribute lists, nonresident I30
  bitmap and split MFT RO native fixture tests all pass. RW fenced for
  listed MFT; compressed/listed writers refuse.
- Bounded resident extending pwrite, truncate grow/shrink/O_TRUNC, file size
  and duplicated parent index update: 3-block old/new journal v3, actual
  CREATE→write→size changes and four QEMU metadata cuts + recovery
  interruption, exact raw proof and stock remount PASS.

- Bounded same-directory rename and closed resident unlink, MFT generation
  advancement and mount-local retirement: 9 actual QEMU fault cuts, 2
  interrupted recovery cases, independent exact raw/native oracle PASS.

- Bounded native empty mkdir and rmdir, including nested directory/file
  creation, nonempty and open refusal, MFT retirement, 10 actual faults
  + 2 interrupted recoveries, exact raw/stock verification PASS.

Next work, in order:
1. Broader RO compatibility, especially native LZNT1 compressed data and
   attribute lists, test independently with stock ntfs3 and real fixtures.
2. Broader rename, index leaf edits and larger allocation, with full independent
   metadata and crash consistency verification.
3. Expand nonresident allocation/truncation and index layouts without
   weakening writer ownership and replay proof.
4. Optimize actual workloads against same-VM stock ntfs3, repeat trials and
   report all workloads. Prioritize correctness over a single faster number.

Never load modules on host, never touch host block devices/real Data,
never publish or install. Keep a disk reserve, test regular synthetic
files only in isolated QEMU with no network or host shares.
