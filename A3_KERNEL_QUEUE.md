# A3 bounded N-caller v3 epoch: kernel integration design

Goal: actual durable O_DSYNC throughput, not changing v3 data/marker
barriers or old/new semantics. A1 same-inode pair verified, A1b cross-slot
completion bundle verified, A2 cross-owner proof in a sibling branch. A3
uses the same v3 per-member descriptors, one ordered certificate, exact
physical allocation proof, cache publication and whole-epoch retirement.
No real disks or host module loads; only disposable synthetic QEMU images.

## Admission and lifetime

* Separate opt-in queue policy, initially requires async v3 and explicit
  static grouping. A2 multiowner optional; reject incompatible mount flags,
  live superblock mismatch, or reconfigure. Old pair/legacy paths unchanged.
* Strict synchronous kiocb, O_DSYNC/O_SYNC, existing ordinary fully allocated
  nonresident DATA, aligned full 4KiB blocks, per-request ≤128KiB. No partial
  RMW, growth/resident/direct/nowait/mmap/splice/metadata mutation in queue.
  Same mount, signal/TGID, current credentials, file credentials, flags,
  ioprio; same-owner disjoint logical ranges, independent owners only in A2
  mode. Every combined member's physical plan must be disjoint.
* Before copying user bytes reserve a bounded admission ticket (e.g. 16
  captured requests maximum, each ≤128KiB: bounded 2MiB). No filesystem or
  queue locks while ticket wait or user copy; interrupt allowed only before
  publication into queue. Each original syscall owns its copied input,
  stack request, original file/inode ref and per-request plan until durable
  completion. Once pending, wait uninterruptibly, no early return/use-after-
  free; release ticket exactly once after result consumed.
* FIFO ready queue guarded by independent mutex. Idle first request becomes
  leader; others can enqueue copied ready requests while leader is doing
  disk I/O. Select only compatible FIFO prefix, max eight records. Initial
  static mode can gather for one absolute guest jiffy, never extending
  deadline across arrivals; no unbounded wait or bypass of incompatible
  head. Existing pair policy separately preserved. Queue lock never held
  while taking inode/serializer/invalidate locks, touching user memory,
  waiting storage, or invoking Rust.
* Each selected request preflight independently under exactly ONE original
  inode lock -> mount serializer -> that mapping invalidate lock; verify
  current size/RLIMIT/ordinary mapping, exact plan, allocation ownership,
  invalidate/wait existing pages. Same shared signal/RLIMIT and creds as
  original callers. Release all before acquiring next owner; no arbitrary
  nested inode locks or invented lockdep subclasses. No filesystem mutation
  performed in preflight. Existing async mode has immutable FileMapping,
  custom serialized read_iter, no mmap/splice and AOPS refuse folio reads;
  all mapping/growth/metadata mutation paths require legacy journal and are
  unavailable. Original file refs pin parser and inode until completion.
* After all preflights acquire only mount serializer, replan each exact
  member again, check fixed owner+sequence+size and cross-member physical
  targets; no inode lock needed because mapping immutability already proven.
  Direct concurrent writes between preflight and commit are permissible:
  full aligned postimages are independent of old bytes, strict pending
  callers have not ACKed, linearize group at durable certificate. A read or
  fsync concurrent with uncompleted strict request need not include it;
  after ACK read sees overlay and fsync fence covers it. This is not a
  buffered acceptance mode. Refuse on ownership discrepancy/alias/corruption.
* Reserve all n slots before append. If immutable prefix home worker is
  active and insufficient slots, release mount lock and wait for checked
  progress/latch/closing scalar, then replan and retry admission. Else
  synchronous checked checkpoint/drain before append. No slot reuse before
  alternate durable tail, no partial group retirement or partial ACK.
* One bounded Rust vector FFI validates n 1..8 exact C ABI member array
  (64-byte x86_64 layout: file_state, owner, logical, len, plan_ptr, nblocks,
  input_ptr, sequence, zero reserved fields; static C and Rust size/offset
  assertions). Reuse one 32-target temporary plan to independently replan
  and compare each caller's immutable plan before constructing borrowed
  EpochMember array. Rust validates exact full block shape and all owner/
  logical/physical alias rules. Use existing append_epoch_cached_bundled:
  ≤32 descriptor+payload blocks may bundle, larger use existing per-record
  completion phases; still one cert and two explicit barriers. Later
  dedicated log-only multi-BIO can remove the latter completion bottleneck.
* Success only after all payload completions, durable payload flush, sole
  group certificate WRITE, durable marker flush. Publish full group under
  serializer, schedule checkpoint, then set result for each original and
  complete followers. No dereference after completion. Queue mutex selects
  next head as leader before unlock; never lose a promotion or wakeup.
  Before any I/O an unsupported group may return to independent validated
  singleton calls. Once group payload attempted or committed checkpoint
  fails, latch mount, fail every selected request no split/retry; queued
  nonattempted requests receive terminal EIO (or recheck latch as leader).
  Keep counter for actual groups/members/cardinality, max ready/tickets,
  direct singleton, fallback, full-ring wait and terminal failure. At final
  superblock teardown all original file refs gone, no ready/live requests;
  warn if queue/ticket invariant violated, no worker inode refs.

## Proof gates before measurements

1. Pure v3 vector tests: maximal 8 members ×32 blocks, distinct owner and
   logical equal offsets, whole cert identity/cuts, all preflight rejected
   before first I/O if malformed, exact full/partial-free-slot wrap, stale
   prefix/suffix checkpoint interleave, group terminal ambiguity; existing
   v2/v3 and warm-recovery guard regressions. C/Rust FFI stack budget clean.
2. Actual QEMU 4 and 8 original O_DSYNC threads start on barrier, one group
   cert with exact owner IDs, logical/physical plans and ordered CRCs, old
   raw HOME after both/all ACK, native exact new after cold cut; separate
   selected payload/marker/postflush/worker/tail EIO, no split and exact
   replay. Require actual cardinality counters; do not assume scheduler
   groups every workload. Fault after ACK and pending ready queue: all
   waiters wake with correct count/error, no leaked tickets/deadlock. Stress
   queue capacity, reverse owner order, 4KiB/16KiB and 128KiB members, singleton
   and incompatible-overlap controls, same-SB/flag refusal, native clean RO.
3. Matched stock ntfs3 vs verified pair mode vs N queue, exact same
   application calls, e.g. 4×32KiB and 8×16KiB disjoint same 128KiB target,
   separate native prepared owner files; 4KiB small-write case additional.
   O_DSYNC+pwrite+fsync+syncfs per caller, first/warm/16 repeated epochs +
   close/unmount drain included, randomized six reps, identical seeds,
   module/hash and map/bitmap/raw verification. Report actual epoch size
   distribution, bounded wait, p50/p95/max, total sectors/flush/write I/Os.
   No masking outliers or equating native pre-ACK crash guarantees. No claim
   of serial single-caller parity from concurrent grouping.

Open audit before code: precise semaphore/ticket API on target kernel,
queue promotion/completion ordering with terminal wake and unmount,
immutable map proof across every direct writer and readonly mapping path,
exact FFI ABI/stack sizes, existing mount option combination gates. Peer
implements separate log-only multi-BIO after A2; merge only verified commits.
