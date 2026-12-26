# Commit-epoch WAL — architecture decision and kernel integration

## Why a radical group

Observed RoadNTFS M8/M9 ordinary 128 KiB serial synchronous warm ACK is about
5.8–6.0 ms including `pwrite(O_DSYNC)`, `fsync`, `syncfs`. Native comparable
warm call roughly 3.6–4.7 ms. Even eliminating every home checkpoint cannot
make 16 serial ACKs faster than roughly 93 ms at this observed per-write cost;
native sustained 16 writes+drain ~56–73 ms. A pure group cannot batch a future
serial request that has not been submitted. Do not promise serial parity.

For *actual concurrently submitted* records, one group of N requests uses
**two durability edges per entire N**, not 2N. N=8 means 16→2 ordered edges,
8 first-slot marker writes→1, same payload/descriptor bytes. With four 32KiB
writes, record data 128KiB, descriptors 16KiB, one marker 4KiB (vs 16KiB
markers). General group works for nonadjacent logical ranges, separate owners,
and overlapping partial patches (ordered provisional RMW), unlike today's
adjacent two-caller combine. Total duration/ACK tails remain measured, not
inferred throughput. Strict pre-ACK old-or-new guarantee remains; no weakened
single unordered flush or terminal valid-marker bad-payload silent discard.
If latent corruption damages the marker CRC itself, as in v2, it is not a
bitrot-proof system. A valid certificate with damaged member is **EUCLEAN**,
not uncommitted. No claim that native ntfs3 shares full-DATA pre-ACK atomicity.

## Model schema (not production on-disk ABI)

4096-byte blocks, synthetic absolute block addresses. Two alternate CRC-32C
sealed tail headers, fixed modulo slot arrays. Slot holds one descriptor,
up to P full postimages, and reserved marker block. Identity fields include
volume ID, slots, images, total geometry. Descriptor includes absolute member
sequence, group first/count/index, owner generation, logical offset/length,
exact ordered physical plan and postimage CRCs. Group certificate at FIRST
slot includes absolute first/count and ordered descriptor CRC list. Tail
retired sequence MUST be a whole-group boundary. Reuse only after the new
alternate tail is durable. Group count≤8, member images≤32, ring slots≤64.

1. Admit/preflight all members. No persistent mutation if any member invalid
   (can reject whole group; preflight-only fallback is an independent choice).
2. Build full postimages in original transaction arrival order; partial edges
   read latest provisional group image then committed live overlay then home.
3. Write all descriptors/full postimages, wait all I/O completions. Flush all.
4. Publish one group certificate, then flush; exact proven marker PREFLUSH/FUA
   is an equivalent alternative. Whole group becomes visible and ACKable.
   Error after persistent attempt: latch, return errors to all, no fallback
   independent retries. A complete unacknowledged group may survive.
5. Capture complete groups as immutable checkpoint prefix. Home write final
   latest image for each distinct target, flush. Suffix commits can interleave.
6. Reacquire serializer and compare exact captured tail and group identities
   with live prefix. Durable alternate tail ONLY across whole group boundary;
   then release slots. An ambiguous tail error forbids reuse/retry in session.
7. On attach choose valid newest tail; inspect all marker slots in current
   absolute live window. Ignore stale earlier **whole retired** groups, reject
   marker straddling a forged partial tail, out-of-window future marker, gap,
   overlap, identity mismatch, EIO-as-empty. Validate all committed member
   descriptors+CRC+mapping proofs before any recovery home writes. Replay or
   coalesce complete groups in logical order, then durable whole-group tail.

## Real kernel next stage — integration boundaries

New explicit **v3** private anchor magic/size/name and feature flag; never
reinterpret legacy v2 single-marker anchor. Production may retain v2 record
structure and use reserved descriptor fields for first/index/count, but new
magic and layout binding obligatory. Example 32 slots ×34×4KiB + 8KiB tail =
4,464,640 bytes anchor; live and snapshot buffers 4MiB each, group draft cap
1MiB (8×128KiB), descriptors/plan work heap, no huge kernel stack arrays.
Use `kvzalloc` caller-owned bounded storage, no runtime unbounded Vec/BTreeMap.
Current pure `no_std+alloc` model is a reference proof; production fixed
arrays/workspaces and actual NTFS mapping verification must replace its
synthetic map. Use private 64MiB guest images with a new zero contiguous
anchor prepared by guest native NTFS; no host mounts/devices and no active
project data overwritten.

**A1 lower integration risk:** same inode (including different opened FDs),
nonadjacent disjoint aligned full overwrites, 2–8 actual queued synchronous
callers. Keep same `cred`, `signal`, flags, ioprio and original VFS eligibility,
fixed-size plain allocated stream; each original caller copied bytes before
queue, live syscall/file/cred references valid until uninterruptible completion.
Acquire one inode lock then mount serializer. Reuse original full mapping and
range proof for EVERY member; all preflight before persistence, copy into own
bounded draft/live slot. Mark group attempted once any I/O submitted; all
members receive error if failed, no split fallback. Original Kiocb pos/result
and iterator remainder adjusted by each caller after completion. Group lock
never held over inode/mount locks or I/O. Queue bounded, no extra internal
request body allocations beyond owned caller buffers. No wait when no actual
contention (adaptive immediate); bounded opt-in rendezvous only if separately
reported. Full ring blocks outside mount lock; capture whole group prefixes,
not arbitrary record count. Existing async direct overlay reads preserve
coherence. Sync fences/lifecycle/error latch as v2, no mmap/splice/metadata
write in initial v3.

**A2 multi-owner extension:** do not call original internal write function
sequentially and ACK each member; that destroys epoch guarantee. Gather owned
requests before inode locks. Same-process/credentials first. Multiple inode
locks require actual lock ordering proof (canonical inode IDs, lockdep nested
classes, no reverse acquisition). Prefer dedicated fixed-map v3 path with
mount-wide serializer alone ONLY after proof all mapping/size mutations are
refused and page cache entirely bypassed (AOPS/read_folio/readahead/mmap/splice);
otherwise canonical inode+mapping invalidate lock order. No suppressing
lockdep or skipping file-permission/rlimit/error checks. Avoid owner alias via
validated logical-to-physical plan and reject cross-owner collision. Add same
owner partial overlapping writes only after draft overlay RMW proof, then
multi-owner group and QEMU multi-file workloads. Incrementally prove mount
flags, same-superblock/reconfigure incompatibility, close/unmount and freeze
behavior, read coherence, and EIO wakes/terminal latch.

Production FUA helper must be v3-specific: trusted attached geometry,
certificate FIRST offset/magic/count/identity, exact 4KiB clean cache/BIO,
no generic arbitrary raw write path. Payload batch initially existing
per-member checked completion then single barrier; later preallocated
cross-slot array of BH pointers (≤8×33, no kernel stack growth), distinct
verified log addresses, deterministic lock order, submit all under plug, wait
every completion before certificate. No async incomplete payload ACK.

## Actual decisive guest matrix

* Correctness: valid multi-member group (same inode nonadjacent 4KiB/64KiB),
  overlap partial exact after provisional writes; then different owner and
  scattered runs. Early ACK + cut: all members valid, old raw home, exact native
  replay. Descriptor/payload fault before cert: all callers EIO, no commit.
  Certificate/flush ambiguity: complete group allowed, never member subset.
  Actual partial home and tail fault: retained whole group, exact recovery.
  Ring wrap + stale non-first marker, full ring waiter wakes on checkpoint EIO.
  Reject independently corrupted owner/range mapping, malformed group/gap,
  partial-tail record, uncertain I/O, mismatched shared SB. All native reopen
  only after RoadNTFS private recovery/clean handoff.
* Performance: same virtual kernel/cache/device, same seeded regular images,
  exact payload/size/map/bitmap and native RO verify; hot/mixed, contiguous and
  32-run layouts. 1/2/4/8 actual concurrent callers, same operation sizes,
  O_DSYNC + per-caller fsync/syncfs, final drain. Compare exact v3 singleton
  baseline vs epoch grouping vs native for same concurrency, report group
  cardinality distribution, request latency p50/p95/p99, total logical MiB/s,
  sectors/I/O/flush counters. Include no-group serial control and outliers.
  Different guarantees from native explicitly disclosed. Do not measure a
  synthetic userspace model as driver performance.

## Alternatives/limits

A whole-file shadow extent exchange may reduce DATA home write amplification
but needs durable private dirty bootstrap, fully journaled MFT runlist owner
permutation, no crosslinks after recovery, immutable old versions until tail,
shared 4KiB MFT page RMW and native dirty handoff proof. A whole-file 128KiB
copy per 4/32KiB patch can be slower than current log. Native automatic Windows
recovery is not promised absent true native `$LogFile` interoperability.
Conditional hardware atomic home write would require actual advertised power
fail atomic write granularity/alignment/boundary and non-splitting FUA BIO;
otherwise strict WAL fallback. True POSIX buffered mode is separately valid
(ordinary write returns acceptance, fsync/O_DSYNC waits durable group, bounded
queue and errseq), but must compare buffered to buffered, not silently weaken
strict durable ACK mode. Single flush with CRC cannot distinguish terminal
unacknowledged torn group from damaged previously acknowledged group if a
valid certificate reaches disk before its contents.
