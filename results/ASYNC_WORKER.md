# M1b — actual bounded off-thread checkpoint worker in userspace

Stand-alone std Rust wrapper of unchanged fixed-ring protocol (M1 115b585).
No NTFS driver change, kernel install, device mount or actual filesystem
mapping. Deliberately serializes commit, read, and worker checkpoint using
a single mutex. Only ACK path can return before home checkpoint, not a
claim of simultaneous storage I/O. Parent and independent reviewer agreed
on the worker gate after independent model verification.

- Policy threshold <= ring capacity; max delay positive and <=60 seconds,
  best-effort scheduling (not hard real-time). Actual separate worker
  condvar waits for threshold, age, drain request or shutdown.
- Admission waits release mutex when ring full; progress cannot depend
  on a writer keeping lock. No engine request-body queue beyond committed
  ring records. Waiting callers still own their argument buffers, so
  this does NOT bound arbitrary caller thread/memory consumption; future
  kernel capture requires appropriate separate admission resources.
- Complete postimage writes serialize last-writer-wins. Atomic one-block
  partial patch reads newest committed image, merges and commits within
  the same admitted lock, not split read+write. No actual user pointer
  is passed under a kernel lock; this is std userspace API.
- Commit returns only after same two ordered flushes of payload and
  commit marker. sync_ack reports current committed durable sequence and
  failure latch, not real VFS fsync and not native clean handoff.
  drain captures a monotonic commit target and waits durable home/tail;
  later commits may be included. Worker checkpoint still uses both
  barriers, retire/reuse afterward only.
- On actual ordinary write/flush Error, worker latches, exits and wakes
  waiters; no ambiguous retry or rollback of acknowledged records.
  finish closes admission, joins, returns device plus ordinary error
  status; explicit caller can reopen/recover. No cloneable handles;
  borrowed calls cannot outlive finish(self). Drop cannot report errors;
  explicit finish/drain required to observe status. Unexpected panics or
  poisoned locks are outside ordinary device Error model, not claimed
  panic-safe recovery or kernel-ready lifetime management.
- Start requires already recovered clean state. No native driver may
  open pending private WAL. No metadata or mapping change support.

13/13 release tests and clippy passed, including original crash sweep,
80 actual concurrent commits across 4 threads + two overlapping-block
disjoint-byte patches (82 strictly ordered complete commits), low-traffic
timer, drain while writes continue, explicit shutdown and raw exact home,
worker checkpoint I/O failure following two acknowledged writes and
exact recovery, commit failure after durable marker flush with permissible
complete unacknowledged transaction.

Independent reviewer external worker tests 2/2 pass: actual concurrent
disjoint-byte patches both survive; independent partial home-persistence
failure after ACK (first home and 512-byte prefix of next written) woke
all three drain waiters with EIO, refused subsequent operations, joined
and returned recoverable device, exact raw replay + sentinels. Prior
516 actual Wal cut snapshots and separate reference model remain green.

Regular-file entry point:
  cargo run --release --offline --bin roadntfs-redo-model -- demo-async-new NEW_FILE
Creates only an explicitly new disposable regular file; two real threads
commit partial patches, worker finishes, independent reopen verifies
all homes/sentinels. No physical power-loss guarantee from sync_all.

Checkpoint policy matrix 233a54f is a separate synchronous policy
experiment, not a benchmark of this worker. For the actual worker,
measure entry-to-ACK including mutex/queue, final drain-inclusive total,
all barrier calls, pressure/tails and raw readback before performance claims.
