# Experimental A3 strict bounded N-caller v3 epoch

Separate clone `f33fe73` verified combined A1b+A2 base. No native metadata
mutation, no real device/host mounts/module installation, no change to
strong v3 two-phase durability/recovery/whole-group semantics. New explicit
`experimental_redo_epoch_queue` requires async v3 and static group policy;
adaptive pair policy conflicts, live same-SB mismatches/reconfigure refused.
Optional existing A2 distinct-owner admission and A1b payload bundle flags.
Recovery format unchanged v3; current binary can recover any valid v3 group
without new admission flags. Old A1-only binary fails closed on pending
cross-owner groups; native only after private replay/clean drain.

## Implementation

Bounded 16 tickets BEFORE eligible copied input allocations (max16×128KiB
captured eligible queue memory, not a global memory cap on ineligible direct
writes). Original synchronous syscalls retain copied bytes, stack requests,
exact plans and live file/inode refs through completion. Queue mutex only
protects FIFO ready list, actual bounded one-jiffy gather and promotion; no
filesystem or storage operations under queue lock. Choose compatible FIFO
prefix up to8 with same shared signal/TGID/cred/f_cred/flags/ioprio, full
aligned fixed ordinary DATA, same-owner logical disjointness. A2 optionally
allows distinct files with equal logical offsets. Select each owner's
preflight serially under one inode->mount->that mapping invalidate lock;
never acquire arbitrary N inode locks. Original file refs pin immutable
parser/map, redo forbids metadata/growth/resident conversion and mmap/
splice, async read_iter bypasses pagecache and AOPS refuse read/readahead.
Final mount serializer rechecks each identity and range, re-plans exact
physical mapping in Rust vector ABI (64B asserted C/Rust offsets), rejects
cross-member physical aliases before any log write. Full aligned postimages
can linearize after concurrent direct writes. Compatible ready prefix is
FIFO; pre-I/O unsupported group fallback uses original independent calls and
may interleave/overtake later promoted operations (not a global FIFO claim).
Shared RLIMIT changing while waiting is not corruption, original fallback
can recheck. Once append entered or committed drain fails, no split retry.
Reserve all n slots, release serializer to wait for immutable checkpoint
prefix retirement when necessary, no partial epoch tail reuse. Exact all
payload writes complete; optional ≤32 descriptor+payload block bundle;
large groups choose original per-member completions before any I/O. Both
payload barrier and sole ordered certificate marker barrier remain. Publish
all n records under serializer only after durable cert; ack every original
caller then next ready head promotion; terminal latch drains pending EIO,
ticket waiters release through original lifetime. Actual histogram, max
ready/active, ticket waits, fallback, terminal drains are logged at teardown.

## Exact normal artifact

Module SHA256 `50b5aab775414969094ecc379e0b9d546b24108596414392ff11e38da807c9a9`,
`tmp/binaries/queue-normal-verified.ko`. Normal Kbuild and final rebuild
warning-free, identical SHA restored after explicitly test-only build, no
`RNTFS_TEST_EPOCH_QUEUE_DELAY` or `RNTFS_REDO_TEST_SNAPSHOT_DELAY` marker.
Full `tmp/queue-final-model.log` 147/147 tests +2 historical ignored.
New pure actual v3 code tests: eight one-block members with forward/reverse
completion and 114 physical persistence cuts, all-or-none group plus prior
durable home, eight-member cert/wrap, no partial retire; max 8×32 postimages
across wrapped ring, insufficient slot and physical alias refuse pre-I/O,
large fallback all eight records, exact replay.

Actual normal suite `tmp/redo-epoch-queue-normal-suite-90akfzh4`, log
`tmp/queue-normal-suite.log`: exact option guards; 8 simultaneous original
O_DSYNC callers, each pwrite+fsync+syncfs, 16 rounds same 128KiB file small
separated 4KiB ranges, 128 records histogram [1,1,1,2,1,1,1,12] (12 full
8-member epochs; 19 grouped epochs plus singleton), all raw/native exact.
8×16KiB×8 rounds 64 records histogram [0,1,0,0,0,1,0,7], 7 actual eight-
member large fallback groups still one cert each, exact native. Distinct
owner four lanes each, 8 callers×16 rounds 128 records histogram
[0,2,2,0,2,2,0,12], 20 groups incl17 actual cross-owner, all20 bundles, exact
native/bitmap/maps/raw. Overlapping two caller and serial control only
singleton. No fallback/terminal in successful normal cases, max8 captured
ready/active for those workloads. Not timed or throughput claim.

## Separate deterministic test-only module

SHA256 `4a51b0b4e81217741ed64a1509081ffb96e933ef16a34211da6c0a54ccf9a40e`,
`tmp/binaries/queue-delay-test-only.ko`, built with
`KCFLAGS='-DRNTFS_TEST_EPOCH_QUEUE_DELAY -DRNTFS_TEST_SNAPSHOT_DELAY'`.
Fixed 50ms gather, 100ms after-selection pressure and 150ms snapshot
pre-home delay ONLY for reproducible correctness proof. **Never benchmark
this module**, no normal latency claim. No protocol/order/error bypass.
Actual `tmp/queue-delayed-suite.log`, root
`tmp/redo-epoch-queue-delayed-suite-4lvi1bmm` all PASS:

* Same-owner and distinct-owner real eight-member sole cert after all
  original pwrite O_DSYNC and both fences ACK, raw HOME still OLD at cut,
  descriptor/CRC/owner/physical exact, native exact NEW after private replay
  without queue/bundle/admission flags.
* Selected member payload WRITE EIO and marker WRITE EIO: all8 callers EIO,
  no valid cert/no split, raw and native OLD. Actual block trace eight exact
  descriptor+payload extents complete before first FF0, sole certificate
  WRITE completion0, postflush FF−5: all8 EIO but complete unacknowledged
  group valid, native exact NEW (allowed ambiguity).
* Actual home WRITE EIO after all8 ACK and both fences: seven NEW and one
  OLD home blocks with old tail retained; actual tail WRITE EIO all8 NEW,
  old durable tail; both exact native recovery.
* **24 simultaneous eligible callers, max16 captured tickets/ready, 8 ticket
  waits, 8 queued terminal drains**, first eight-member group payload EIO,
  all24 error/no split/no stranded caller, no valid cert, queue histogram
  zero durable groups, raw unchanged except private log, native exact OLD.
  Deterministic test delay evidence only, not scheduling/latency claim.

Peer independent raw/trace verifier `c99345b` in separate cow-preview repo
confirmed literal native maps/owner seq, exact ordered cert/postimage CRC,
all unrelated raw bytes, positive I/O trace, native recovery and 24-caller
pressure bound. Original separate A1b/A2/warm guard regressions inherited.

Next: matched stock ntfs3 vs v3 singleton vs static pair vs N queue, 4/8
actual O_DSYNC callers same workload, exact seeds/raw/native/allocations,
first/warm/16 repeat rounds+drain; actual histogram and p50/p95/max. No
single-caller parity inference from concurrent epochs. Dedicated log-only
multi-BIO separate peer branch, both durability edges remain.

## Matched actual 8×4KiB performance: 48/48 complete

`tmp/epoch-queue-bench-suite-ovs0eci_/matrix.csv` SHA256
`d3ef1dd7458a51347f4b64da43583297c2cd7902ce4b51729714ff64db2fabfc`,
`tmp/queue-bench-small-matrix.log`. Six randomized rounds × two physical
layouts × four modes, same explicit O_DSYNC+pwrite+fsync+syncfs per each
of 8 independent FDs, first/warm and 16 repeated 8-caller rounds + full
close/unmount drain, raw/native/allocation/mapping exact, unchanged seed
and normal module hashes. Separate 4-row smoke excluded from the prespecified
matrix; every full matrix row retained. Medians ms (1-run /32-run):

| Mode | Warm round | 16 rounds + drain | ACK p50/p95 (1-run) | ACK p50/p95 (32-run) |
|---|---:|---:|---:|---:|
| v3 singleton | 55.230 /49.286 | 1022.673 /1001.789 | 49.053 /63.220 | 49.213 /60.643 |
| static pair + bundle | 42.812 /48.011 | 931.206 /933.239 | 43.826 /55.903 | 44.822 /54.494 |
| actual N queue + bundle | 10.853 /9.448 | 244.353 /263.052 | 7.848 /15.813 | 7.966 /16.763 |
| stock ntfs3 | 7.827 /7.041 | 141.003 /142.317 | 5.296 /6.663 | 5.400 /7.616 |

Paired queue/v3 sustained ratio .222/.268 (4.50×/3.73× improvement, 6/6 each);
queue/pair .247/.281 (4.05×/3.56×, 6/6). Paired queue/native sustained
1.747/1.887, still slower (all six); warm1.355/1.397 (one 32-run queue win,
large 1-run outlier retained). Actual queue all144 ACKed records per sample,
13–17 full8-member certs/sample (histogram, not assumed grouping), no
fallback/terminal, max8 captured. Median sustained flush completions
v3 314/315→queue72/73 (native313/313.5), sectors4288/4292→3360/3364
(native1424/1408), write I/Os722/722.5→364/365.5 (native563/561). This is a
large actual concurrent durable throughput gain with same two barriers,
not parity, not physical hardware throughput or single-caller proof.
Current fixed descriptor per small write and ring capacity8 force more
log/home writes and checkpoint than native; packed payload+descriptor ring
and/or explicit wider capacity next architecture. Native's pre-ACK crash
semantics and metadata behavior differ; our redo remains fixed DATA only.
