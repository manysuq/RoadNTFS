# RoadNTFS experimental redo WAL model (M0–M1)

**Standalone synthetic regular-file / in-memory prototype only.**
Not an NTFS driver, not a Linux kernel module, not native NTFS $LogFile.
Do not use it on a real filesystem. This crate deliberately has no block
device or mount functionality, and does not change the existing RoadNTFS
repositories or install anything. No external dependencies.

Architecture note: ../ROADNTFS_REDO_WAL_TODO.md. The exact existing strict
driver baseline is rust-ntfs-kernel 1676649; independently verified prior
ordinary DATA optimizations c395c27, 0ddf2bd, d320057 live in separate
checkouts. This crate does not merge them. Existing measurements are not
evidence of performance of this prototype or of parity with kernel ntfs3.

## Format and durability model

For the first userspace gate, use two alternating 4 KiB checked tail
headers, and 2–64 fixed ring slots. Each slot contains one descriptor,
1–32 complete 4 KiB postimages (fixed maximum space per slot), one
separate commit marker. Logical sequence starts at one, monotonic/no wrap;
physical slot cycles modulo capacity. A durable tail retires a contiguous
committed prefix. Layout and identity are checked. Init requires zero entire
log area; old format never implicitly reinitialized. File-backed adapter only
accepts explicitly new disposable regular files for creation. Existing
RoadNTFS undo anchor (256 KiB; RNTFSU01/v3) is a different format.

- Submit descriptor and checked full postimages, wait for flush.
- Publish separately checked commit marker binding exact descriptor/sequence,
  then flush. Only successful second flush permits acknowledgement and
  publication as a committed logical view. No prior home write.
- Committed overlay is newest complete postimage per home index. Reads of
  unaffected homes go to the backend. The old raw home can lag the overlay.
- Checkpoint an ordered committed prefix. Repeated home indexes inside
  the prefix coalesce to the latest version in that prefix, no later
  pending version is retired. Write complete home images, flush, publish
  alternate tail header, flush; then reuse retired slots.
- Reopen checks both tail headers, chooses the latest intact adjacent
  generation, checks all slot markers, accepts only a contiguous committed
  prefix, validates entire descriptor and postimages before any replay. An
  ordinary read EIO is a hard error, never a missing marker. Old slot
  records at/before tail are ignored. Full ring refuses before I/O rather
  than overwrite unretired records.
- Any attempted persistent write/flush failure latches the live instance.
  No retry after ambiguous commit; a complete durable unacknowledged
  transaction may survive. Prior acknowledged transactions survive all
  modeled ordinary cuts unless superseded by later committed writes.
  Reserve enough tail generations for every pending transaction even when
  checkpointing one at a time; refuse sequence/generation exhaustion before
  persistent I/O. No false successful checkpoint/retirement.

Assume device flush success means prior completed writes persist, and
previously flushed sectors remain intact across subsequent ordinary
power loss; a failed write/flush may persist none, some or all of its
writes. Simulate sector subsets and alternate tails. No guarantee against
lying flushes, later media corruption, CRC collision or simultaneous
independent loss of acknowledged marker and all evidence. A valid
unacknowledged commit and durable acknowledged commit look the same; a
genuinely lost final marker and uncommitted torn marker can look the same.
This is not a storage integrity or bitrot detector. Physical power loss
is not tested by a successful regular-file sync_all.

Fixed mapping synthetic home indexes and opaque caller owner/sequence are
not a proof of actual NTFS file/block ownership. Before any kernel/NTFS
integration, preserve the original checked plan and ownership proofs,
separate read-overlay and raw log I/O, handle direct BIO/readahead
coherence and worker/inode lifetime. No metadata operations, no allocation,
no native driver dirty-log interoperability, no mount implementation.
No async worker yet: checkpoint invoked explicitly in synchronous userspace
tests. Full-durable sync semantics are not equivalent to a deferred
memory-only staging acknowledgement.

## Running

    cargo test --release --offline -- --nocapture
    cargo clippy --release --offline --all-targets -- -D warnings
    mkdir -p tmp
    cargo run --release --offline -- demo-new tmp/new-unique-synthetic.img

CLI only creates a new file, refuses existing paths. It creates two
overlapping commits, proves overlay differs from home before checkpoint,
reopens committed records, checkpoints and verifies exact raw home after
reopen. Regular-file sync_all used; no actual NTFS or device mounts.

## Verified gate

Release test run: 8/8 integration tests pass. Tests cover 112 append
cuts with a previously acknowledged transaction; 112 reused-slot
append cuts after durable retirement; 4,312 checkpoint + repeated
recovery scenarios; full/range/error guards, read EIO, finite ring
wrap, exact coalescing and initialization. Independent logical oracle
compares whole synthetic home region against complete old/new state;
no partial acknowledgement. Sector subset simulation does not enumerate
all possible real hardware behavior.

Independent peer in sibling roadntfs-redo-review: 2,176 initial /
739,296 repeated recovery snapshots of separate reference model and
516 actual Wal snapshots, plus generation regression and read-EIO
control. Peer found and reproduced generation exhaustion at partial
retire; fixed per-pending generation reservation, then peer reran
successfully (5/5 abstract, 3/3 external tests).
Actual CLI run: durable commits 1,2 with home still old and overlay exact;
reopened prefix checkpointed; verified raw home with retired=2.

Only prospective benefit: two durable barriers per strict commit on
ack path plus two per checkpoint prefix. Actual storage traffic,
queue latency and drain time must be measured, including sustained
ring wrap, before performance claims. Native ntfs3 comparison requires
future equivalent verified filesystem integration and authorized
isolated testing; this model cannot establish it.

## M1b worker extension

See results/ASYNC_WORKER.md. A separate std AsyncWal worker now checkpoints
in the background with bounded ring admission and a single serialized
writer/read/checkpoint mutex. It does not claim simultaneous I/O or actual
kernel/NTFS integration. The strict ACK protocol and unchanged on-disk
format remain. The earlier M1 remarks about explicit checkpoint describe
the previous core-only gate (115b585). The synthetic matched checkpoint
policy experiment (233a54f) and all raw per-run results are in
results/CHECKPOINT_POLICY.md and CSV. Worker tests are separate from that
synchronous policy benchmark.

    cargo run --release --offline --bin roadntfs-redo-model -- demo-async-new tmp/another-new-synthetic.img
