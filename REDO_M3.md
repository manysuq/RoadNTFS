# Actual kernel async DATA redo (M3)

M2 974af98 verified synchronous gate. Explicit experimental_redo_async /
experimental_redo_async_init, same private persistent format as M2, new
off-thread checkpoint and committed postimage cache: one 128 KiB per
8 slots (1 MiB) preallocated before mount, C-owned state/scratch, fixed
ordinary allocated nonresident DATA map, no metadata mutation or
allocation/growth/resident writes. Copy to retired cache slot before
append; record becomes visible only durable marker. Raw recovery I/O
unchanged; mount validates all pending records and replays before
exposing filesystem. No native dirty-log compatibility.

Under same mount writer lock, cache lookup reverse committed physical
plan for coherent reads and edge RMW; latest committed postimage wins.
Initial async read_iter bypasses pagecache entirely to avoid direct BIO
stale data; checked logical map, EOF/initialized-size zeros, sparse,
resident and existing checked compressed reader (compressed cannot be
a redo write target). mmap/splice and direct/nowait flags refused;
AOPS read_folio/readahead disabled and folios released. Sync M2/old
path unchanged. Not production read optimization yet.

Dedicated per-mount WQ_UNBOUND|WQ_MEM_RECLAIM delayed work, threshold4
trigger, first pending low-traffic delay100ms best effort, capacity8
hard bound. Worker takes same mount mutex, no inode/user refs, applies
immutable ordered postimage records, one home flush then durable tail,
retire/reuse. Full ring synchronously drains after successful fixed-map
RMW/cache preflight without waiting on worker under mutex. No
path mutation until full proof; worker error latches all subsequent
ordinary access/sync and retains durable log. All acknowledged writes
keep same durable payload and marker flush. fsync/syncfs still issue
original/equivalent explicit flush fence; async home checkpoint not
required for ACK durability (same-driver replay). Clean unmount closes
admission, cancels and joins worker outside mount lock, drains durable
home/tail, frees worker/cache/state. Unexpected worker lifetime fallback
cleanup precedes state release; failed mount before exposure never
schedules. Freeze refused, same-SB sync/async mismatch refused. No
claim actual hardware power-loss or native dirty-log interoperability.

## Verified actual kernel

- Kbuild Arch 7.3.8, full 124 models passed (2 old ignored), new exact
  cache overlay/ordered checkpoint model and prior recovery model.
- scripts/redo-m3-test.py real QEMU ordinary tests: first actual two
  overlapping partial O_DSYNC writes returned ACK, verified latest overlay,
  abrupt guest-only cut; independent raw home entirely unchanged and
  durable markers seq2/3 with old retired tail1. Sync M2 recovery on
  same disk reads exact new bytes, stock ntfs3 native clean reads exact.
- Actual background home WRITE EIO after successful pwrite ACK, worker
  fails, fsync/syncfs/read/write all surface latch; raw marker durable,
  recover exact new through synchronous redo/native clean and raw entire
  image outside reserved log. Peer independently checked exact sector,
  each descriptor/marker/postimage CRC/identity/physical plan/new bytes,
  overlap preserved, whole exact outside log (3/3).
- 24 ordinary partial commits with overlap and ring progress, fsync/syncfs,
  worker drain/unmount, synchronous redo and native independent clean read,
  exact raw normalized volume, retired25. Same-SB sync/async mismatch,
  mmap/freeze guards, EOF and resident read test PASS.
- After cleanup hardening full existing M2 real regression and M3 repeat
  both PASS, 124 model tests pass. Logs and exact module preserved in
  tmp/redo-m2-regression-after-m3.log, tmp/redo-m3-final-suite.log,
  tmp/redo-m3-model-full.log, tmp/binaries/redo-m3-verified.ko.
  First M3 independently reviewed exact fixtures tmp/redo-m3-suite-47_bnji0.
  Two real early ACKs are not inferred from timer: actual old raw home
  and markers validated independently before recovery.

## Performance gate

No host Btrfs/user-space results mixed into kernel measurements.
New guest/redo_bench.c + scripts/redo-bench.py: same actual 128 KiB
O_DSYNC pwrite+fsync+syncfs on 1/32-run ordinary synthetic layouts,
first/warm separately; 16 sustained calls and full final clean unmount
drain included. Sync redo vs async redo vs actual native ntfs3 same
guest/kernel/cache/disposable source. Native guest prepared new exact
contiguous log area on independent previously validated synthetic
layout clones. Seed prep 2/2 PASS (tmp/redo-bench-suite-2r3xgr9j).
No benchmark claim until all samples independently verify.
