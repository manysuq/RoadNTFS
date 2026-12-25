# Read-path optimization experiment (local, VM-only)

Baseline: `4b2ea4f`. All work here is in a separate checkout; no host filesystem
module loads, host mount/boot changes, real disks, network shares, or external
publication. All images are independently prepared synthetic regular files,
cloned inside this checkout. `make bench` attaches the Rust and stock kernel
ntfs3 versions **read-only in the same VM** (2 vCPU/768 MiB QEMU TCG, CPU affinity
6–7, cache=none). Every repetition uses identical logical fixture bytes and
checks the same workloads/checksums. Cold = guest drop_caches, not physical
storage cold; host contention can influence TCG timings. No claim of native
hardware throughput or full NTFS compatibility.

## Changes and integration

- `de7fe0c` asynchronously submits completed pagecache readahead batches;
  `a57f97a` hardens the module-unload epilogue drain. Whole locked folios only,
  kernel bio folio iterator handles merged bvecs, folio_end_read receives the
  actual bio status, no Rust/inode/superblock pointer retained in completion.
  Demand read still has checked synchronous fallback. Inode teardown waits
  for locked folios, then RCU and Tasks-RCU protect the callback's final tail.
- `ff47f53` stores a bounded complete validated I30 snapshot only for
  **immutable RO** directory inodes (never experimental-overwrite/journal
  writable namespaces); at most 512 entries per directory, 4 MiB reserved
  budget per mount, no extra inode references. Incomplete/unsupported/
  failed snapshots use original walker instead. Cached lookup still validates
  actual target MFT sequence, type, FILE_NAME and complete FileMapping.
  Directory iteration preserves tree order and resumable offsets. Once
  published under inode mutex with release/acquire, snapshot is immutable
  until VFS inode eviction; budget released there. The checked MFT record
  from successful index lookup is reused during inode instantiation instead
  of reading and USA-fixing it a second time; mapping validation not deferred.
- `8f1118b` queues a small adjacent MFT block window (<=32 KiB) only on a
  cold snapshot lookup buffer miss, strictly inside initialized MFT data in
  the same validated contiguous run. Normal bh_read retries demand failure;
  no persistent extra MFT cache and no speculative reading of file data.
- `61a18f3` and `59f0f64`: common ASCII names avoid UTF-8/UTF-16 iterator
  overhead in Rust and C VFS hash/compare. Use actual mounted UpCase table,
  not host locale/case mapping; fallback for all non-ASCII, including folded
  equal names of different UTF-8 lengths.

The main branch has evolved independently. Keep its journal hiding checks in
lookup/iteration; the cached iteration callback context **must be the same
wrapper** its `rntfs_emit_index` expects, not necessarily raw dir_context.
Do not enable directory snapshots on writable metadata mounts unless a future
implementation supplies proper invalidation. If integrating the inode helper,
pass NULL for root/new inode unless the caller has the exact already checked
record; preserve newer FileMapping fields (e.g. compression) and the existing
mount journal/resident semantics. Directory i_private type/lifetime must not
be confused with other journal/metadata directory state. Add mount budget
initialization and release snapshot on inode eviction, before freeing sb state.
For scripts/run.py, add only the readstress/readfault/readfault-once/mftfault
guest variants and extend fault guard without removing journal variants.

## Measurements (milliseconds, median)

Baseline was one independent guest run (3 repeats per driver/workload/cache).
Final is aggregate of **three separate complete guest runs**, 9 samples per
driver/workload/cache with alternating order. Lower is better. All 600
successful raw samples across baseline, intermediate and final builds are
in `results/readperf/all-benchmark-samples.csv`; no outlier dropped.
The unsuccessful first MFT prefetch attempt (bh_read returns +1 for an already
uptodate buffer; subsequently corrected and retested) is also preserved.

| Workload | Cache | Baseline Rust | Baseline ntfs3 | Final Rust | Final ntfs3 | Final native/Rust |
|---|---|---:|---:|---:|---:|---:|
| Sequential 64 MiB | cold | 143.350 | 84.338 | 82.047 | 85.778 | 1.05× |
| Sequential 64 MiB | warm | 20.917 | 21.136 | 21.000 | 20.888 | 0.99× |
| Random 4 KiB ×2048 | cold | 395.532 | 321.592 | 329.952 | 328.137 | 0.99× |
| Random 4 KiB ×2048 | warm | 4.258 | 4.255 | 4.554 | 4.376 | 0.96× |
| List 180 ×10 | cold | 7.063 | 13.914 | 3.864 | 15.613 | 4.04× |
| List 180 ×10 | warm | 4.009 | 2.922 | 0.646 | 3.008 | 4.66× |
| stat 180 | cold | 23.319 | 8.031 | 7.719 | 8.447 | 1.09× |
| stat 180 | warm | 1.183 | 0.792 | 0.980 | 0.809 | 0.83× |
| Open/read/close 180 small | cold | 28.540 | 16.684 | 12.218 | 17.309 | 1.42× |
| Open/read/close 180 small | warm | 1.969 | 1.661 | 1.703 | 1.516 | 0.89× |

Cold Rust wins four of five workloads in these aggregate medians; random read
is effectively parity. Warm listing wins substantially; warm data near parity,
warm stat and small file reads remain slower than stock. Directory cache is
inode-owned and reclaimable like VFS metadata, not a pinned benchmark preload.
Cold stat/small improvements include actual cold MFT read-window prefetch.

## Validation

- `RNTFS_CPUSET=6-7 make test`: 12/12 parser unit tests incl actual I30
  snapshot-vs-tree, all 180 records exact/casefold, cache-capacity refusal,
  forged sequence rejection, mixed UTF-8 byte-length/volume collation; actual
  RO guest smoke + boot/USA/run/dirty malformed mounts all PASS.
- `make rw-test`: original bounded-overwrite branch full RW suite, concurrent
  byte writes, first + mid-request fault injection, independent native remount
  and whole raw image proof PASS. Snapshot remains disabled on RW.
- `make readstress`: four real RO guests PASS; 6 repeated load/mount/unload
  cycles with 24 reader threads, 1536 exact random reads and accompanying
  case-insensitive metadata reads, mmap, WILLNEED and immediate unmount,
  96-byte getdents64 buffers and exact cookie seek; actual persistent block
  READ fault -> EIO on repeated reads and SIGBUS on mmap in guest; one-shot
  speculative read failure -> exact retry; persistent MFT READ fault not
  cached as valid inode, unrelated lookup remains readable.
- All three final `make bench` guests PASS (180 benchmark samples), exact
  SHA256 of fixture files both drivers, all synthetic attached RO image
  hashes unchanged. Original RW seeds and rejected/fault clones retained
  expected raw bytes. No kernel panic/warning during successful runs.
- Kernel Rust object undefined-symbol list retained; no panic references.

Limitations: no KASAN/lockdep/memory-failure injection/physical power loss or
real NTFS volume test; no metadata mutation implemented here. Main project's
journal/namespace extensions require separate full regression after integration.
