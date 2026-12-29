# Direct Standard: exact parent FILE_NAME / I30 prerequisite

Follow-up to #80: pure bounded byte admission and candidate formation only.
Existing kernel writer paths, defaults and publication authority are unchanged.
The target profile is the already registered fixed allocated initialized file,
one exact native name/root directory, 4KiB clusters/INDX, 1KiB FILE, 512B sector.
No journal, kernel sink, or recovery protocol is added.

## Why the whole 56-byte duplicate matters

In pinned Linux v7.3.8
[`ni_write_inode / ni_update_parent`](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/frecord.c),
the ordinary metadata update constructs the complete duplicate from SI birth,
mtime, ctime, atime; native DATA allocation and size; attributes and extension
info. It updates the FILE_NAME and calls
[`indx_update_dup`](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/index.c)
for the selected matching parent I30 entry. Either a resident root entry or an
INDX node can hold the match. The
[native structure definitions](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/ntfs.h)
show the 56-byte duplicate and independent parent/name identity; index ordering
compares names rather than size/timestamps. These are source facts, not a
claim that a Linux driver always completed every dependent write.

A directly observed subtlety in both newly generated registered fixtures:
the target FILE_NAME duplicate initially has stale `data_size=0`, while
I30 already records `16777216`, the actual stream size. Copying that stale
FILE_NAME into I30 would be wrong, as would insisting both initial duplicates
already agree. The candidate reconstructs the *full* 56 bytes from actual SI
and DATA, preserving the existing name/namespace/home and references. The
target has ordinary ARCHIVE (0x20), no extended data/reparse/EA flags or
secondary names, no growth/allocation or atime change. Other attributes, FILE
LSN, other timestamps, names, tree topology and all unrelated bytes are not
changed. The immutable enrolled starting state may have the observed stale
duplicate; after candidate construction both updated duplicates must agree
with the actual reconstructed native SI/DATA. This is the intended duplicate
**effect** for that bounded profile, not a measured stock equivalence result.

Source hashes of the additionally read files (not vendored):
```
f68d6960eb07d115f599a347168dd3ad851f62f9fb83b3cded4e5be2e6a86f1e  fs/ntfs3/index.c
cba697587926a59770bc04962769b8b15b2d9267ec78d379d6cb719e5ee706c4  fs/ntfs3/ntfs.h
```

## Component and bounds

`research/standard-direct-native/parent.rs` adds pure `admit()` and `next()`;
the original #80 SI-only and guard APIs still use their original strict
shape rules. The specific directory parser accepts FILE flag 3 for the root
record; prior FILE-only admission still requires flag 1. This is not a
universal filesystem parser and deliberately rejects unsupported shapes.

- Match target FILE identity/sequence, single resident FILE_NAME and complete
  name/home reference (root FILE 5, actual sequence), exact native initialized
  fixed DATA shape and ordinary attributes. Independently validate the
  original and current entire target and root groups. Permit only exact
  selected metadata fields, not unknown mutable ranges.
- Parse the named resident `$I30` index root, verify filename collation rule and
  geometry. If external, parse the named nonresident INDEX_ALLOCATION mapping
  pairs and the resident I30 bitmap. Caller-supplied pages must cover every
  allocated logical VCN in order, at the exact independently decoded LCN (no
  sparse runs, duplicate physical clusters, unresolved bitmap holes, or
  extra/missing pages). Bound to <=128 index blocks and depth <=8; less common
  formats are refused. This is stricter than general NTFS.
- Traverse the entire root/INDX tree in logical in-order, with every active
  index page reached exactly once; verify entry lengths, terminal flags,
  child links, MFT refs/home and name keys. Duplicate full identity or folded
  equal names are refused rather than assuming case or DOS-alias tie behavior.
  Use the exact original/current supplied 128KiB native $UpCase bytes with
  idempotence/ASCII folding checks. Pinned native ownership and the authority
  for those bytes must be established separately by the caller.
- Require the unique target reference, sequence, home, namespace and name.
  Compare every nonselected group and INDX image byte-exact. At the selected
  object, independently fix up both images then compare all logical bytes
  except SI/duplicate and the mechanical USA words. Those replacement words
  are *not* a hidden mutable field exemption: all restored logical trailer
  bytes are compared at their actual positions unless the exact duplicate
  spans them. Preserve raw USA geometry and the native log LSN.
- The next target group is a new exact native FILE plus USA; update the
  selected root entry or exactly one external INDX block with new duplicate
  and independent forward USA. For external selection the entire root group
  remains unchanged. The actual generated target duplicate crosses a sector
  trailer, so copying raw 56 bytes without rebuilding USA would corrupt it.
  `View` reads restored words and the candidate regenerates every USA entry
  and sector marker from the patched logical bytes. Current and future
  postimages are compared against the pinned seed; no generic cleanup.
- Return only a hypothetical target group, parent group, and optional exact
  selected INDX page/VCN/LCN. No write permission, durable marker, lock or
  allocation authority. No property of actual storage is inferred from
  successful in-memory reconstruction.

## Verified ordinary generated fixtures

Cloud used Debian official package `ntfs-3g` tools v2022.10.3, the repository's
existing registered synthetic fixture builder and standalone Rust 1.85.1
(edition 2021, -D warnings, -O). Newly prepared 128MiB regular-file NTFS
volumes, sparse and 1024-bystander dense MFT; no device or actual mount.
After preparation all reads and candidate formation were read-only/RAM.
The independent Python oracle resolves MFT, mirror, root index, volume
bitmap and UpCase using native mapping, validates the selected named streams
are allocated and disjoint, independently traverses the actual root tree,
and reconstructs the entire expected candidate target/root/all-INDX bytes.
The Rust trace produces two successive candidate images in memory and
re-admits each against the original seed. All original file contents and
reserved bytes were independently read by ntfscat; the initially all-FF
$LogFile and the entire seed remained byte-identical.

| Profile | Native tree keys | INDX blocks | Depth | Target VCN / LCN | Duplicate start in INDX | Exact candidate bytes, both updates |
|---|---:|---:|---:|---|---:|---:|
| Sparse | 25 | 1 | 2 | 0 / 4101 | 2544 | 24,576 |
| Dense | 1,049 | 52 | 3 | 51 / 22577 | 2024 | 442,368 |

Both selected duplicate ranges cross logical sector-trailer bytes. The two
independent candidate comparisons cover every byte of both groups and
every native index page on both updates, including all bystanders:
**466,944/466,944 exact bytes**. Both re-admissions succeed with both complete
duplicates equal to the canonical actual size and requested timestamps.
No post-generation image byte was written. Actual fixture hashes and
coordinates are recorded in [results.json](results.json).
This is a **named-stream mapping/byte oracle**, not the exhaustive live
kernel owner census or a clean native mount after a writer.

Two additional standalone unit tests passed (resident I30 exact update,
USA wrap and second admission, independent incompatible refs/home/collateral/
UpCase declarations refused). All six #80 regressions pass again including
65,534 USA generation cases. The native trace also refuses incompatible
binding/LCN, undeclared index page, and changed unrelated INDX bytes. These
are static declaration checks, not experiments with an interrupted writer.

Reproduction with authorized standalone NTFS tools on PATH and Rust:
```
rustc --edition=2021 -D warnings -O --crate-name standard_direct_native \
  --crate-type rlib research/standard-direct-native/lib.rs -o /tmp/libstandard_direct_native.rlib
rustc --edition=2021 -D warnings -O \
  --extern standard_direct_native=/tmp/libstandard_direct_native.rlib \
  research/standard-direct-parent/trace.rs -o /tmp/standard-parent-trace
python3 research/standard-direct-parent/reference.py --trace /tmp/standard-parent-trace
```
The script generates its own regular-file images in a temporary directory;
it accepts no input device or disk image.

## Exact remaining kernel integration gate

This fills the missing I30 byte-effect prerequisite in #80, but enabling a
kernel metadata sink is not justified yet. Concrete additional authority
requirements:

1. Extend the **separate opt-in** enrollment schema and trusted external pin
   to bind the independently resolved original root FILE group, complete I30
   native allocation/bitmap and all active INDX groups, and native $UpCase
   identity/bytes. #74's pinned RTL5 enrollment contains only original
   target/reserve, control-record and volume/mirror groups. Obtain bounded
   seed data through an external authorized synthetic enrollment, not by
   trusting the image's own self-description. Never substitute arbitrary
   drive-derived baseline bytes on re-admission.
2. #74's complete `typed_audit` checks overlap against `Protected[72]`;
   only listed protected ranges have exact owner/alias guarantees.
   The native root's named INDEX_ALLOCATION is not a protected range.
   Its overlap branch unconditionally rejects `a.named`, so blindly adding
   owner 5 or suppressing that predicate is wrong. Add exact typed named-stream
   identity ($I30, kind INDEX_ALLOCATION, native root sequence and stream
   geometry) and each protected run, including allocation ownership and exact
   cross-owner alias checks against **all** allocated MFT attributes, not just
   the fixture's named streams. Protect root group/$UpCase identity as well.
   Bound scratch capacity for all new ranges and include their exact geometry
   in the immutable key. Preserve existing fallback/refusal behavior.
3. At mount and each mutation independently resolve and compare actual current
   target, root, mirror, I30 and UpCase through coherent native cache refs.
   A complete semantic new baseline comes only from the precise candidate
   reconstructed and successfully completed within this mount, or exact
   pinned-seed-or-canonical validation on a later explicitly clean reopen.
   The canonicalized bystander/bitmap census must run with that exact current
   proof; no stale certificate or generic mutable-field exemption. The pure
   helper currently uses large research stack values and scans the complete
   tree; move large buffers to explicitly bounded caller-owned kernel workspace
   before any FFI call. A faster future exact compare may reuse a completed
   tree proof only after full current-byte equality; do not skip observed data.
4. Compose #80 dirty gating and checked data+metadata writeback with the
   actual slow paths, locking/rank semantics and positive exact postimage
   comparison. Refuse on any unsupported shape, error or disagreement,
   never clear native dirty state before a quiescent successful drain/flush.
   Native log must already be empty and remain exact; no replay/erase or
   new claim of restart recovery. Use only separately gated sinks for the
   verified target/guard/root/I30 pages.
5. Then ordinary clean synthetic QEMU with complete independent DATA+SI+
   FILE_NAME+I30 native readback and stock same-effect verification, bytes,
   flush and time, including ordinary clean re-admission. No claim of
   interrupted-write recovery. No such kernel module or QEMU run is part of
   this stage; there is no speed number to report.

Strict, Witness-S, existing frozen-SI Standard and #73–79 native transactional
research remain unchanged.
