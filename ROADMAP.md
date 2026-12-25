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

Next work, in order:
1. Broader RO compatibility, especially native LZNT1 compressed data and
   attribute lists, test independently with stock ntfs3 and real fixtures.
2. Metadata mutation only with a separately explicit experimental journal
   designed and tested first. No native $LogFile compatibility claim;
   standard driver cannot recover a pending custom journal. In-volume
   preallocated journal, validated ownership and identity, durable undo
   records independent of target blocks, checksummed dual headers,
   independently tested interruption points and fail-closed recovery.
   Do not mutate NTFS metadata before crash/recovery proof.
3. After the transaction engine is proven, add resident overwrite, then
   bounded resident create/unlink/rename/truncate via exact NTFS MFT and
   resident I30 mutations. Verify with stock ntfs3, ntfscat and independent
   bytes/metadata/bitmap checks; unsupported layouts remain refused.
4. Optimize actual workloads against same-VM stock ntfs3, repeat trials and
   report all workloads. Prioritize correctness over a single faster number.

Never load modules on host, never touch host block devices/real Data,
never publish or install. Keep a disk reserve, test regular synthetic
files only in isolated QEMU with no network or host shares.
