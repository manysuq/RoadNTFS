# M7 actual overlapping immutable prefix checkpoint

Explicit async-only experimental_redo_overlap_checkpoint flag, never live
mode switch. Separate preallocated heap snapshot state (bounded ≤8KiB)
and independent initialized 1MiB seq-indexed postimage memory. Capture
exact live prefix under writer mutex; worker performs only ordered,
optionally coalesced home writes and home durability flush outside mutex,
using no live Rust state/cache references and no inode/file pointer.
Original pending records and exact overlay remain live; new commits use
only still-free slots and publish only after their own payload→flush→
marker→flush. Global device flush may additionally persist older/newer
writes but does not publish an uncommitted record. Worker reacquires lock,
checks exact old descriptor, tail, slot and full Record prefix, publishes
alternate durable tail for that prefix only, then moves suffix metadata
and frees old absolute-sequence cache slots. New suffix still overlay and
replayable. No tail on failed home or concurrent ambiguous append;
all later I/O latched, durable marker still recoverable. Preserve full
home→flush→tail→flush persistence ordering. Finite timer for every suffix.

Full ring: before RMW or invalidate_lock, release mount writer lock while
holding the same ordinary inode lock (worker has no inode refs); wait on
C progress epoch/error/closing only, never unlocked Rust state. Wake all
on completion/failure/closing, recheck plan/capacity/latch under lock.
No simultaneous synchronous fallback while worker snapshot outstanding.
Normal unmount stopping admission, cancel/join before freeing memory, final
synchronous drain if healthy. Frozen/live policy changes still refused.
Existing non-overlap async/sync/undo remain independent. No native $LogFile
or broad metadata/mutable-map support introduced. No host install/device.

Model: 130 passed / 2 historical ignored, new interleaving tests suffix
append before each home write/flush and immediately after flush, exact
live overlay and suffix after partial retirement, all 15 ordinary home/
tail cut cases with durable suffix, stale prefix refusal, ring wrap and
full ring stays full after home flush until durable tail. Warning-free
Kbuild with explicit bounded forward record shift. Normal verified module
tmp/binaries/redo-m7-normal-verified.ko SHA256
0d0d2684049aa7022692e7ab698175dd65048703905d41c1a1eca76f7508a115.
No test-delay marker in that binary.

Final natural actual QEMU REDO_OVERLAP_SUITE=PASS, disposable 32-run file,
80 O_DSYNC+fences and exact immediate overlay, complete native/raw clean
both noncoalesced and coalesced modes. Natural actual home-phase ACKs
11/2, appends before prefix retirement 29/19, 20 retired prefixes each,
retained suffix observations 29/19, waits0 (no full ring in natural run).
Actual abrupt overlap cut: five ACKs, durable retired4, pending suffix1;
all descriptor/postimage physical plan and CRC exact, preserved non-target
bytes, native exact replay. Actual ordinary worker WRITE EIO after ACK,
fsync/syncfs/read/write latch, exact new native recovery. Previous
corrected natural suite independently verified (home ACK9/3) with stricter
raw home version ≥ durable retired. Logs tmp/redo-m7-final-suite.log,
fixture tmp/redo-overlap-suite-bei_6vk6; previous tmp/redo-overlap-suite-6igur8ct.
Initial fault fixture incorrectly hit preliminary READ, preserved rejected
log; corrected fixture shape-only before full write and exact overlay.

Separate deterministic **correctness-only, never benchmarked** module
compiled KCFLAGS=-DRNTFS_TEST_SNAPSHOT_DELAY, bounded 150ms guest delay
immediately after immutable capture and unlock, exact test-only kmsg
markers; production/timed module has no marker or delay. This tests ring
liveness without claiming real storage timing. Clean80 and native exact,
18 actual full-ring waits/wakes. Separate actual home WRITE EIO after eight
ACKs filled ring; ninth enters real wait (test marker) then returns EIO,
all durability/read fences latch; exactly eight pending markers/CRCs, no
ninth and exact native recovery. Independently verified 2/2. Test-only
binary tmp/binaries/redo-m7-test-delay-only.ko SHA256
9204d65661e7e17ff4d1090e73be4652c52cd725d34f82b3294371dd5385e82f.
Fixture tmp/redo-overlap-suite-8fvflbk3, log tmp/redo-m7-test-delay-pressure.log.
Earlier private throttled stress waits0 retained as failed liveness
observation, tmp/redo-overlap-suite-bthgx_s1; never used in timings.

Matched performance separately runs unmodified normal binary on exact
same native-prepared synthetic layout, hot full repeat and mixed ordinary
32KiB/4KiB writes, all O_DSYNC+pwrite+fsync+syncfs plus final clean drain.
Adjacent same-FD pair separate. Keep all observed rows and classify native
full-DATA guarantees accurately. Do not infer native parity from model
or natural concurrency counters alone.
