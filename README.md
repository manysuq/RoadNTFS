# Buffered POSIX DATA acceptance model (separate explicit mode)

Pure Rust no_std+alloc model, no real file, NTFS driver, device, syscall
or kernel I/O. It explores ordinary buffered-write semantics over the
already proven generalized epoch WAL, NOT a change to RoadNTFS's strict
durable-per-write mode. The upstream model is copied byte-for-byte from
roadntfs-group-redo-design b940f58 (offline local vendored dependency).
No external packages.

Ordinary non-O_DSYNC pwrite acceptance becomes visible in a bounded
volatile stage. A successful ordinary write is NOT a durable ACK: a
crash before a successful fence may lose its not-yet-committed bytes.
O_DSYNC/O_SYNC pwrite, fsync, syncfs and successful clean drain still
require an ordered durable epoch certificate before success. Every
committed epoch remains all-or-new with the original payload-durable
then certificate-durable barriers; no home before marker. Complete
unacknowledged epoch after an ambiguous error is permitted.
A successful fence protects all prior accepted operations, even when
their files had different FDs/owners. This model conservatively flushes
global FIFO prefix, stronger than per-inode fsync.

In the first prototype, each request stays a separate ordered member of
an epoch (no merging away individual semantics); partial-overlap
postimages are constructed by the existing generalized core with
provisional prior member overlay. A stage read starts from newest
durable WAL overlay/home and applies newest volatile byte patches in
admission order; EOF slack stays zero to caller and unchanged on disk.
No later fsync can be mistaken for an earlier successful ordinary write.
Once a group certificate completes, remove exactly committed prefix and
publish durable frontier under same serializer. If writeback fails,
latch actual error and never split retry uncertain group; subsequent
fences/write/read refuse. Previously durable log remains recoverable.

Bounded queue: up to8 staged requests, up to 1MiB actual accepted Vec
capacity (configurable smaller bound), plus at most one bounded prefix
copy during model append and existing bounded durable core/cache.
Caller-owned memory outside admission not counted. A production kernel
must bound input capture before queue ownership (fixed pool/permit), not
allocate unlimited sleeping task buffers; build borrowed prepared
postimages or use fixed scratch rather than model cloning. Backpressure
commits oldest prefix, never drops or bypasses; checkpoint only
already-durable groups to free ring slots. Geometry/config derived from
one checked Layout + immutable Mapper (no separately mismatched owner
sizes/counts). No mutation of mappings or file metadata allowed.

## Tests/evidence

`cargo test --release --offline -- --nocapture --test-threads=1`
9/9 PASS, ordinary persistence cuts total312:
- 80 single fence phase cuts, including volatile/full/torn outcomes of
  actual model writes or flush error, prior successful fence maintained.
- 232 multi-epoch ring pressure cuts with slots2, five accepted requests,
  successful earlier fence, home/tail failures and group retirement
  boundaries. Recovered sequence exactly old/complete prefix at
  certificate boundaries, never partial group; exact bytes/guard/home
  after recovery drain.
- Stage no write/flush before pressure/fence, cross-block partial and
  overlapping writes visible, two owners, unaligned EOF, raw slack and
  guard unchanged; unsynced crash drops all volatile stage.
- successful fsync actual group markers before raw home and recovery
  exact; O_DSYNC fences earlier ordinary writes, later unfenced accepted
  suffix may vanish; bounded actual Vec capacity and record count.
- invalid admission no writeback even with a full stage; post-fence
  home error latches and recovery restores durable, not volatile suffix.
- Same 64 ordinary byte-range requests, final exact data/clean drain:
  - strict sync each write: 195 Device.write, 130 Device.flush calls
  - buffered ordinary writes with final fence: 139 writes, 18 flushes
  - buffered ordinary write then fsync **every call**: 195 writes, 130 flushes
  This is actual model I/O count, not timing or device throughput.
  Buffered final-fence workload has different per-write guarantees
  from strict (same final fence), do NOT present as strict speedup.
  Per-call fence control correctly gives no improvement.

Existing vendored epoch model proof tests cover recovery recuts and
complete group durability, separate from this wrapper. No threads, panic
safety, actual scheduling/liveness, real NTFS map/ownership, native
mount or physical power-loss tested by this pure stage model.

## Kernel architecture proposal (after independent actual A2 gate)

Current actual kernel v3 A1 permits only same-inode disjoint aligned
two-member requests. This model depends on *general multi-owner,
partial-overlap epoch proof* from A2, not A1. Do not copy std allocations
or whole model into kernel.

1. Preserve existing explicit strict async DATA redo behavior/default.
   Add a separate mutually exclusive mount policy `experimental_redo_buffered`
   only with generalized epoch format, fixed initialized plain nonresident
   files; no metadata/growth/resident/truncate/append/mmap/direct/splice
   support. Same-superblock mode mismatch/remount rejected. Advertise
   difference clearly to user. Strict synchronous request never
   acknowledged just because buffered. Same on-disk durable certificates,
   new mode must reopen with exact pending epoch semantics.
2. Stage admission under inode/mount serializer after full range,
   owner/sequence, bounds and mapping proof. Copy user bytes once into
   private bounded mempool, no user pointer or mutable inode map borrow
   retained by worker after original call; store immutable checked
   logical owner+sequence+range and exact plan, or owned inode refs with
   explicit no-deadlock ordering. Worker revalidates exact native map
   proof before committing; mapping immutable in this mode. Maintain
   C monotonic accepted/durable/progress/error epochs for wait queues;
   no unlocked Rust slices/refs. Separate preallocated stage/append/
   immutable checkpoint buffers. Backpressure waits before RMW or
   inval lock; wake on progress/error/closing; no worker waits for
   caller-held inode. Stage memory includes temporary caller admission,
   not only logical stored request length.
3. Readers use newest stage patches above live durable WAL overlay,
   custom checked read path (no stale VFS pagecache), preserve EOF,
   partial reads, raw slack, short copy semantics. A stage full-block
   overwrite may avoid prior raw read only with exact coverage; edge RMW
   performed at append under serializer from latest durable overlay plus
   earlier provisional group members. No cross-owner physical alias.
   Do not expose staging to raw parser or recovery. Existing immutable
   snapshot worker may home only durable prefix while staged suffix
   remains visible, never use stage as home source.
4. Trigger worker on actual queued requests/bytes or bounded age; timer
   begins at first staged item, no indefinitely reset postponement.
   No artificial delay to strict fence: capture global accepted target
   and immediately force oldest epoch(s) until durable target, caller
   needn't wait for future requests. Fsync/syncfs(w=1)/O_DSYNC require
   durable prefix (not home retirement), but separate final clean drain
   explicit in tests. sync_fs(wait=0) schedules only. Standard
   `errseq_t`/mapping_set_error plus mount failure latch on asynchronous
   commit/checkpoint EIO; no future success after discovered error.
5. Closing stops admission and wakes every waiter, cancels and joins
   worker outside write lock, commits all staged prefix and retires
   all durable records before clean native handoff. If error, report
   failure, never pretend clean; retain durable log. Ordinary system
   writeback/freeze needs explicit unsupported gate or exact drain,
   no unsafe raw metadata changes.
6. Actual private QEMU correctness before performance: two files and
   different FD partial overlapping writes, accepted state visible
   and raw unchanged before fence; abrupt pre-fence loss allowed,
   post-fsync exact durable certificate before home and crash recover;
   mixed O_DSYNC, concurrent read/stage visibility, stage pressure,
   full ring & error waiter wake, writeback error and earlier successful
   fence, home/tail failure and recovery recut. Verify exact owner/map/
   raw unrelated bytes + stock ntfs3 read only after clean.
7. Only then matched same private seeds, CPU, payload, threads, kernel
   native controls. Separate 64/512/4096 ordinary buffered writes
   plus final fsync and clean drain, fsync every K=1/4/8/16, O_DSYNC
   single and concurrent; report acceptance latency *and* fence latency,
   total+drain throughput, queue depth, actual epoch group counts and
   I/O/flush counters. Compare native ordinary buffered vs explicit
   buffered, and strict vs strict. Never hide deferred delay or compare
   ordinary acceptance to O_DSYNC. No parity claim until actual results.

Strategic choice: generalized epoch A2 first; enables both true
concurrent strict append and optional buffered batching using the same
durability protocol. COW native extent swap can cut second large data
write but not strict ACK floor, requires separate native bootstrap/map
ownership proof, and is poor for small writes. Explicit buffered mode
may improve normal workload significantly without pretending ordinary
write return is durable; strict requests retain existing guarantee.

**Warm-reopen correction:** `Buffered::open` now stabilizes the independently verified nonempty committed prefix with a recovery-only flush before exposing its durable frontier or permitting home replay. A failed prior certificate flush may leave a complete but volatile marker visible to a warm reader. A new deterministic test proves failed guard returns EIO with no home writes and cold OLD, successful guard makes complete NEW survive another cut before home. No extra flush on empty clean reopen. All 10 tests pass, original 312 cuts and exact operation counts unchanged. This mirrors the discrete actual kernel recovery guard, not new deployment work.
