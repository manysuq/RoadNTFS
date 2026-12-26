# RoadNTFS experimental COW extent exchange correctness model

This standalone pure Rust model is a protocol proof fixture, NOT an NTFS
parser, kernel driver or real device test. No production paths, native
metadata, block devices, system settings or mounts. Companion to actual
kernel redo branch `rust-ntfs-kernel-redo` (fixed DATA). Separate design
from generalized multi-member epoch WAL under independent review.

## Why this architecture

Current strict full-DATA redo writes full new DATA to log, payload
flush, durable marker, then full DATA home (or coalesced latest) and
home/tail flushes. Ordinary in-place native ntfs3 does not provide our
same transaction-wide old/new DATA contract. Serial synchronous ACKs
cannot lose the payload-before-marker persistence edge under arbitrary
reordered/torn I/O without an atomic-record assumption or weakening
fail-closed interpretation of committed corruption. Group epochs can
amortize two barriers across concurrent requests, not one serial caller.

Extent exchange instead writes new DATA once into a preallocated private
shadow pool slot, plus a bounded metadata redo record containing both
before/after exact MFT-page images, flushes, then publishes one durable
marker. On ACK live logical target maps to shadow extents, pool record
maps to old target extents. On later checkpoint only metadata pages go
home. Native allocation bitmap unchanged: a permutation of already
allocated, exclusively owned physical clusters. No data rehome, no
new allocation or cluster release. Old target/pool version extents are
never reused while referenced by an unretired transaction. Initially
only exact whole-cluster range swaps in plain initialized nonresident
unnamed DATA on a fixed geometry, same allocated/initialized/logical
size, exact pool size class, no compressed/sparse/attribute-list/streams,
no arbitrary metadata or growth. Refuse if mapping pairs would not fit.

Approximate uncoalesced write amplification for one D-byte aligned
transaction touching two 4KiB MFT pages: DATA redo D+8KiB log and D home;
COW D shadow +24KiB descriptor/marker/old-new images +8KiB metadata home.
D=128KiB: ~2.06× vs ~1.25×; D=32KiB: ~2.25× vs ~2×; D=4KiB: ~4× vs ~9×.
Hot repeated current redo coalesces home every ~4 records (128KiB ~1.31×),
so COW advantage small there. COW benefits larger disjoint aligned writes,
NOT tiny updates or necessarily single O_DSYNC ACK latency: same two
ordered durable commit phases and somewhat larger metadata payload. A
hybrid uses DATA redo for small writes and COW for large fixed extents,
with group certificates for concurrent admitted operations. Do not mix
modes per request until their common recovery/overlay proof exists.

## Core invariants

* Every physical data cluster owned exactly once, target/pool mapping
  exchange is a permutation; immutable owner/sequence and other attrs,
  allocation bitmap unchanged and verified. Shared physical MFT page
  updates combined into one exact full postimage preserving unrelated
  records. Raw partially checkpointed T/P mappings CAN transiently
  crosslink or tear; no raw native mount correctness is claimed then.
* Durable native dirty guard before any actual COW metadata publication;
  leave/clean only after all home metadata + durable tail, exact complete
  ownership state. Model two redundant private control heads REQ Entering,
  Active, Leaving, Clean with CRC and monotonic generation, and symbolic
  Volume primary/mirror flag pages (may tear). Entering is durable before
  changing dirty flags, Active only after both dirty durable. Leaving
  durable only after all map pages and tail, clear flags then Clean. Native
  clean handoff safe even if crash during enter/leave; external force mount
  / concurrent native write during private mode unsupported. Real kernel
  needs exact durable before/after raw MFT3 and MFTMirr guard records, USA
  validation, stable MFT-stream mapping, no fabricated native $LogFile.
* Marker binds exact descriptor, old/new full metadata images, immutable
  owner/range, exact shadow physical blocks and their DATA checksums. All
  shadow + descriptor/images durable before marker writes; marker durable
  before ACK. Error after durable marker may leave complete unacked swap,
  never torn ACK. No early reuse of any historical physical data referenced
  by unretired records. Pool index not reused before its own transaction's
  durable prefix tail; subsequent swaps pin superseded shadow in newer pool
  entry. Uncommitted write may change only free private pool contents, not
  visible old target.
* Recovery validates complete contiguous marker sequence and all payloads
  before ANY home write. Old-overlay reconstruct earliest before image
  of every touched metadata page, replacing raw torn/crosslinked pages;
  unaffected raw pages retained. Independently validate global permutation
  then reconstruct each exact swap old/new page and expected shadow DATA
  checksum; reject any discrepancy. Apply final metadata prefix images,
  flush then durable tail, idempotent on interrupted recovery. Retire only
  known durable prefix. After clean exact target data native-visible.

Model metadata images, checksums and data blocks are deliberately small
symbolic encodings, no actual NTFS runlist codec or native dirty-bit
semantics asserted. Actual kernel integration requires independently proved
MFT record pair editing+USA and restore on tear, $Volume/$MFTMirr exact raw
control records, old-overlay global run ownership audit, immutable live
map generation refresh under inode/mount locks and recovery proof before
any image mutation. Group A fixed-map kernel is lower-risk first concrete
implementation; COW model establishes feasibility and conditions, not
performance measurement or a production driver.

## Model evidence

`rustc --edition=2021 --test -O -C overflow-checks=yes cow_model.rs`.
Synthetic 4-state persistence outcomes per outstanding block: none, full,
first-half tear, last-half tear, independently for each incomplete flush
window. The five-transaction scenario covers dirty enter/leave, shared
metadata page swap, repeated target range moves, prefix checkpoint with
live suffix and reuse of retired pool slot/ring. 48,003 persistence cuts,
14 raw native-clean states all coherent and no lost ACK, 96 dirty torn or
crosslinked raw states correctly recovered, 121 interrupted-recovery cuts
from a dirty torn/crosslinked page, plus repeat recovery from a *CRC-valid*
raw crosslink between distinct metadata pages. Acknowledged target bytes
always exactly a permitted complete transaction prefix, unacknowledged
complete marker may survive. Pinned pool reuse rejected before any I/O.
Control head Entering/Leaving binds exact symbolic metadata witness;
actual dirty transition must bind full native primary/mirror images.

This confirms the *abstract protocol*, not native MFT/USA/bitmap/kernel
implementation; COW whole-file/range mapping swap is a larger risk and
may not lower serial strict ACK latency. Choose generalized group epoch
fixed-map implementation first, then consider exact large-extent COW
translation only after native metadata old-overlay + dirty guard proof.
