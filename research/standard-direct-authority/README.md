# Direct Standard: supplemental exact named-owner census

Follow-up to #81. This is the separately verified full native authority gate
for the proposed explicit unlogged, dirty-gated mode. It is not a storage
writer, a durable transaction certificate, or a live kernel lease. Existing
#74 kernel paths, controls, Strict, Witness-S, and default mounts are unchanged.

## Why this proof is needed

The #74 `typed_audit` checks all allocated records and physical runs against
its original `Protected[72]` list. Its overlap predicate assumes unnamed
attributes, and its protected MFT area comprises the enrolled record groups.
It does not establish exact exclusive ownership of the root's external I30
allocation. Turning off `a.named`, accepting another stream with the same
numeric kind, or checking only the target I30's own native mapping would be
unsafe. Real fixtures include other named nonresident streams, including
`$Bad` and `$SDS`; they are not skipped.

`research/standard-direct-native/authority.rs` adds a supplemental exact
owner proof for the explicit bounded direct-mode candidate. It independently
checks the entire **supplied current** native MFT snapshot (every initialized
FILE, including unused-record shape and every allocated nonresident attr),
both native allocation bitmaps, the exact supported stream identities and
all their complete physical runs. It is intended to be composed with, not
replace, the existing #74 gate and its control/data mapping checks.

- One protected **named** subtype only: registered root FILE 5, its actual
  sequence, INDEX_ALLOCATION (0xA0), exact UTF-16 `$I30` name, VCN start,
  LCN start and complete allocated run length. No generic named stream
  exception. Matching owner, kind, name alone is insufficient; every
  overlapping run must match the precise owner/sequence/kind/name/logical
  and physical range with native attribute flags zero, exactly once.
- Protect full original MFT stream allocation (which covers parent/target/
  reserve/control/guard/UpCase FILE groups, including the uninitialized
  allocated MFT tail), MFT allocation bitmap, $MFTMirr, already-empty
  $LogFile, volume allocation bitmap, $UpCase data, existing target/reserve/
  control DATA and all I30 runs. All are distinct by physical cluster,
  require allocated volume bits and exact initialized stream shape. Any
  physical overlapping bystander run, including a different named
  attribute or partial overlap, denies authority.
- Every allocated native record must match its MFT bitmap bit, have valid
  USA, nonzero sequence, correct record number and no base-extension or
  attribute-list layouts. Inactive records are verified but do not grant
  ownership. Parse all resident/nonresident attributes, stream names and
  complete mapping-pair chains, including sparse bystander segments.
  No sample, digest of current bytes, or assumed ownership lease replaces
  exact comparison. Refuse unsupported geometry/record/run count.
- Native geometry is the current restricted synthetic 128MiB, 4KiB clusters,
  1KiB FILE, 512B sector profile; <=4096 initialized FILEs, <=32 runs per
  attr, <=320 protected runs (10 specifically defined streams). Actual MFT
  allocated space may exceed initialized length; its whole mapped allocation
  is protected rather than dropping the extra clusters.
- The already validated #81 full I30 tree binding and #80 exact guard pair
  validator are applied to the original and **current** raw groups and all
  current index blocks before any authorized-shape exception. Compare every
  other initialized native FILE byte exactly; current full MFT is then
  decoded for the all-owner census, not silently replaced with a seed.
  Native boot, full both bitmap bytes, control, UpCase and empty logfile
  must match the externally pinned seed. Both primary/mirror groups must
  agree and hold the specified actual flag shape. A shape match does not
  independently authorize clearing dirty or attest past durability.

## External baseline binding

A new pure domain-separated, ordered, length-prefixed seed framing binds
actual target/root/reserve/control identities/sequences, volume geometry,
boot, full initialized MFT, both complete native bitmap streams, mirror,
UpCase, empty logfile, control bytes and every logical INDX block with its
physical LCN. Root and target groups are within the full raw MFT payload.
An external expected SHA-256 digest is required in `bind_seed()`. The
expected value must come from the separate trusted synthetic enrollment
(initramfs adapter in a future implementation), not a digest generated from
arbitrary media at mount. The hash provider must be the trusted kernel
SHA-256 adapter, not an arbitrary user-selectable function. The pure host
trace uses GNU sha256sum via pipes and the independent Python oracle creates
the framed SHA-256. A wrong pin is refused. Verified pin means baseline
identity only; it is not proof of actual current bytes or I/O.

This extended framing is intentionally **not** a new RTL5 on-volume control
format. Existing #74 trusted original enrollment/control checks must remain
in force. The new extra trusted snapshot must be delivered separately,
hash-bound and bounded; no untrusted disk enrollment.

## Bounded caller-owned workspaces

Original #81 used large Rust value copies that would not fit safely on a
kernel stack. Added explicit caller-owned kernels-ready scratch shapes for
the admission and candidate helpers:

- `authority::Workspace` (decoded FILE workspaces for guard+parent) and
  caller-provided bounded `Span` array and 1KiB record scratch.
- `parent::admit_in`, `parent::next_in` use reusable decoded FILE slots and
  `CandidateSlots` supplied by the caller, including target/parent/INDX
  complete outputs.
- `check_guard_in`, `next_guard_in` use separate decoded guard scratch and
  caller-supplied 4KiB output; no old USA generation rollback. Original
  convenience host wrappers are still available, not for direct kernel
  invocation.

Actual optimized host Rust 1.85.1 x86-64 workspace sizes (bytes): admission
6336, max protected span array 15360, candidate parent workspace 4224,
candidate guard workspace 2112, candidate output 12312, plus 1024 record
scratch and caller guarded block output. The host trace actually places the
workspaces/candidate buffers off-stack in Vec/Box. These are bounded apart
from the actual pinned/current full metadata snapshots.

Host disassembly showed original #81 `parent::checked` stack subtraction
16984 bytes, reduced to 2904 (own function frame, excludes registers/callers).
Before this refactor the first authority prototype's own audit subtraction
was 4328; now 1256. Current `parent::walk` own subtraction is 3688, new
`parent::next_in` 1016, `check_guard_in` 16 and `next_guard_in` 24. This
is a concrete improvement, not a proof of call-chain stack safety under
the eventual kernel compilation/FFI and task stack. Actual kernel artifact
still needs its own stack check.

## Verified ordinary generated fixtures

Official Debian ntfs-3g tools v2022.10.3 created the same bounded registered
128MiB regular-file synthetic fixtures via the repository builder. After
preparation, only read operations and in-memory candidate formation.
The independent Python oracle decoded the native MFT and protected streams
from boot/MFT mappings, independently scanned every allocated record's
nonresident mapping pairs and native bitmaps, and compared the whole exact
set of protected identities and complete run matches to Rust. Candidate
states were initial, ordinary hypothetical dirty+updated timestamp/duplicate,
and a second updated timestamp/duplicate plus fresh clean guard. All actual
read-only fixture contents remained unchanged; *no candidate was written*
to the image. No mount, replay, or interruption tested.

| Metric | Sparse | Dense |
|---|---:|---:|
| Initialized MFT FILEs | 77 | 1101 |
| Allocated FILEs | 32 | 1056 |
| Nonresident attributes / physical runs / sparse runs | 19 / 21 / 1 | 19 / 22 / 1 |
| Other named bystanders | $Bad, $SDS | $Bad, $SDS |
| Protected native runs | 13 | 14 |
| Protected allocated clusters | 6,753 | 7,060 |
| Overlap comparisons per full pass | 273 | 308 |
| All I30 blocks / tree keys | 1 / 25 | 52 / 1049 |
| External pin payload bytes | 2,475,806 | 3,734,630 |
| Exact candidate bytes, both updates | 174,080 | 2,689,024 |

For the final caller-workspace build b83492e, all three current-shape
admissions per fixture agree with the independent all-owner oracle.
**2,863,104/2,863,104 exact candidate bytes** across both cohorts, including
all initialized raw FILEs, mirror and all I30 blocks, not merely selected
metadata. Pinned native streams/bitmaps/controls/UpCase and native DATA readback
are exact. Each input seed remains byte-identical. Two native named-owner
unit tests refuse wrong name/owner/sequence/kind/range and named or unnamed
bystander overlaps; wrong external SHA pin, insufficient span workspace and
changed UpCase declarations also refuse. These are static declaration tests,
not storage failure exercises. All six #80 and two #81 standalone regressions
again pass (10 tests total with the two new). Source and exact generated hash,
span identities and workspace results: [results.json](results.json).

No kernel timing or NTFS3 benchmark is implied by these host proofs. In
particular, no estimate of practical throughput from this static audit alone.

## Exact remaining integration boundary

This completes the named-owner **byte and allocation proof over supplied
snapshots**, not a live kernel implementation. Before enabling the separate
explicit dirty-gated normal path:

1. Build the actual trusted initramfs seed/pin adapter and bounded parser.
   Verify the external expected SHA with the kernel provider; retain immutable
   pinned seed data and original RTL5 control pin. Do not construct any seed
   certificate from current disk data. All block offsets must be obtained
   from the verified native mapping and pinned identity, not from arbitrary
   parameters. No new automatic mode selection.
2. Collect the **actual current** raw MFT, bitmap, mirror, I30, UpCase, log
   and control bytes through the current coherent native buffer references
   with the existing exclusive scope and writeback serialization held.
   Independently verify the exact full current native MFT/tree/mapping
   relationships against the external pin. The pure Snapshot API proves
   the provided bytes; it does not prove which live cache reference supplied
   them or whether they stayed coherent between reads. That is the remaining
   specific transport/locking obligation; no stale mount certificate or
   raw external writers. Grouped exact comparisons can optimize this only
   after preserving all relevant live-byte checks.
3. Allocate the bounded caller workspaces off-stack, verify real kernel
   build/FFI alignment, lifetime and stack use. Bind the pure candidate to
   the checked predecessor and narrowly allow only exact native registered
   target DATA plus expected target/guard/root/selected I30 pages. Compare
   coherent current bytes again at the actual metadata sink; no generic
   arbitrary block-write function. Restore the existing write rank/folio
   timestamp capture and writeback/error accounting for this separate mode.
4. Compose #80 dirty gating and checked flush ordering, including mirrored
   dirty completion before first DATA or SI write, checked ordinary DATA
   and all metadata completion before successful fsync, and clean guard
   only after quiescent successful drain. A dirty/incoherent/unsupported
   history refuses; no attempt to replay/reset any native history and no
   assertion of recovery after interruption. Exact ordinary readback alone
   is not a crash guarantee.
5. The final mode needs actual matching kernel headers/toolchain/QEMU on
   the cloud. The present cloud has the Rust host test tools and regular-file
   fixture maker but no installed QEMU or matching Arch kernel build SDK.
   None was used for this stage. Only after a real build can the separate
   gated normal writer be verified with full DATA/SI/FILE_NAME/I30 native
   clean readback and stock same-effect benchmark. The current proof is
   useful preparation, but active kernel integration is **not** claimed.

No native or private journal, protected real storage, or other write mode
was changed.
