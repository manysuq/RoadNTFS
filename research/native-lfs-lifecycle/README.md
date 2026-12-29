# Native LFS bounded checkpoint dependency and publication gates

Follow-up to #77: pure static graph/codec and in-memory promotion wire shape only. No driver writer, replay, mount, crash experiment, or permission to publish/reclaim/close. Native ordering and bootstrap remain explicitly unverified.


## Bounded checkpoint manifest

The library is isolated, dependency-free apart from the pure #76 wire
codec and #77 placement library, and `no_std`. It accepts a complete
catalogue of codec-validated physical pages (or individually verified
all-FF pages), with exactly their physical indexes. It refuses to infer
absent pages from a partial catalogue. The currently qualified shape has
two distinct active v1.1 RSTR roots whose current LSN equals their
112-byte client restart record, two same-epoch partial-page tail copies
addressing one logical destination, no active transaction table,
supported open/dirty/name table shapes, and a packed, non-wrapping
forward interval. Another geometry, checkpoint state, rejected candidate
replica, page gap, live link that does not resolve or conflicting
eligible physical copies is an explicit refusal. The limits are 1,024
records per root, 8 KiB per client payload, 64 open-table slots and 128
additional dependency references, not claims about general LFS capacity.

For each active root it independently resolves the actual client
restart payload and table-dump opcodes/lengths. It checks allocated
open-attribute slots, MFT DATA slot 24, named slot relationships,
dirty-page target and oldest reference, and all table references.
It enumerates the complete observed **forward interval** from that
root's declared oldest LSN to current, checking packed LSN progression,
within-interval backward links, current root, table references and dirty
dependencies. A preceding client link or old OpenNonresidentAttribute
reference is counted, not presumed irrelevant; open record references
inside the interval become explicit dependencies. It does not interpret
redo/undo effects or the transaction state machine. Hence this is not
a proof of complete replay dependencies and does not authorize retirement.

Exact replica coverage is calculated for every observed record fragment.
A circular page must identify the logical destination and epoch, claim
the relevant record LSN and have an applicable record-end declaration;
a tail must also cover the fragment within its observed prefix. All
eligible physical copies must agree byte-for-byte; there is no selection
based solely on a higher last LSN. Counts are *root incidences*: a record
shared by both RSTR roots is counted in both. The conservative retention
floor uses both verified checkpoint roots and the explicit unresolved
dependencies through #77, with no frontier-advance method.

## Promotion wire shape, not promotion execution

The [pinned Linux NTFS3 LFS reader](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c),
in `last_log_lsn` near its `file_is_valid` branch, transforms a selected
v1.1 tail copy into a circular page: copy its decoded bytes, change the
offset/LSN union to the tail's last_end_lsn, set page count/position to
1/1 and re-protect USA. That is a reader/recovery-side format rule, **not**
a verified native writer's tail publication, promotion or reclamation
ordering.

This library implements just that transform on a separate in-memory
array with explicit caller-chosen USA tag. It accepts a candidate source
only when the static graph has exact coverage for both roots' target
fragments, the source describes the actual latest current checkpoint
and matches its end offset, and the specific bounded catalogue has an
all-FF logical target. It does not conclude the target is free. Both
original tail copies are retained, and no bytes are written back to the
reference. An independent Python field conversion, USA calculation,
full-byte equality comparison, and independent external decoder check
the candidate. No actual mount or replay is performed.

## Verified static result

Final tested code `63f4c5c`, Debian rustc 1.85.1, warnings denied. The
pinned synthetic #75 archive and separate DFIR parser were consumed
read-only; Rust receives the log bytes on stdin. The candidate byte array
was compared privately in process memory and neither published as an
artifact nor stored to a new log/image. Numeric results only in
[results.json](results.json).

| Static evidence | Latest RSTR 0 | Previous RSTR 1 |
|---|---:|---:|
| Declared oldest / current LSN | 1,072,982 / 1,073,073 | 1,069,905 / 1,072,982 |
| Forward interval records | 4 | 80 |
| Exact fragment incidences | 4 | 84 |
| Circular-page coverage | 0 | 82 |
| Physical tail 2 coverage | 4 | 2 |
| Physical tail 3 coverage | 1 | 2 |
| Unique tail 2 fragment incidences | 3 | 0 |
| Checkpoint tables | 2 | 3 |
| Open slots / names | 7 / 3 | 7 / 3 |
| Dirty-page dependencies | 0 | 4 |
| Transaction table entries | absent | absent |
| Historical open-record references | 7 | 7 |
| Within-interval preceding/undo links | 2 | 70 |
| Client links before the interval | 0 | 2 |

Both roots together retain LSN 1,069,905. Tail2 alone covers all target
logical page47 fragments of each root; tail3 lacks three required latest
root fragments, so it is rejected as a candidate source. Tail3's lack of
unique *observed* fragments does NOT make it disposable or authorize
tail alternation. Total 84 root-record incidences, 88 exact fragment
incidences, 4,096/4,096 independently compared in-memory candidate bytes.
Five deterministic in-memory unit tests and ten independent structural
comparison rows passed. The source bytes remained unchanged.

## Publication/retirement/close: necessary obligations, no inferred ordering

What the actual producer must establish is intentionally separated from
format and reachability observations. These are **requirements**, not a
claim that a particular IO sequence is native:

| Transition | Obligations before a real implementation can authorize it |
|---|---|
| Initialize/open all-FF or closed log | Independently verified native client-registration, epoch, log geometry, initial checkpoint and volume state publication. An empty FF file or clean RSTR fields alone cannot supply that contract. |
| Write or alternate tail copies | Verified native partial-page/tail protocol and transport durability; retain every physical copy needed by any possible durable root. No victim selection from apparently redundant prefix bytes. |
| Promote a tail | A native producer rule for publishing the transformed circular page, independent verification of its durable reachability, and preservation of old tail and RSTR alternatives until the verified rule allows otherwise. A candidate wire array is not a storage operation. |
| Publish new restart/checkpoint | All referenced record fragments and table dumps must already be durably reachable using a verified native publication rule. Preserve both older durable roots and their required references until retirement is proven. Native transaction/forget and dirty-home semantics cannot be inferred merely from a newest empty transaction table. |
| Advance oldest LSN / reclaim | Independent proof that no retained root, dirty home, transaction, open-attribute or preceding client link requires the page epoch. Hold the full containing page, not just a suffix. The preceding/historical links in this sample are not classified as discardable. |
| Clean close | Verified native transaction completion and home metadata durability, last checkpoint/root closure, both restart states, and volume primary/mirror state. A latest checkpoint without dirty pages or a zero native volume flag is insufficient: this sample has both active clients and prior-root dirty entries. |

The API returns only a blocked obligation mask for all six transitions;
there is no caller-supplied "trust me" bit, acknowledgement function,
or successful publication decision. The workbook of obligations is not
an executable state machine. Observed older-root dirty entries and
historical links add explicit blockers; even a graph without these
observations still lacks producer ordering and durability authority.

The missing external evidence is now precise: independent ordinary
native producer states in the 4 KiB-cluster / 1 KiB-FILE target profile,
including initialized client registration, ordinary timestamp transaction,
checkpoint/restart/tail propagation and clean close, and a verified native
producer/specification for durable ordered publication and retirement.
A static 512-byte-cluster capture and a Linux recovery-side wire rule
cannot establish those semantics. Do not mount/replay the static sample,
invent native commit/shutdown rules, or use clean tests as crash proof.
No new active writer or benchmark results here.

## Reproduce

From repository root, with the exact two public inputs documented in
[the #75 README](../standard-native-reference/README.md):

    W=research/native-lfs-wire
    P=research/native-lfs-placement
    R=research/native-lfs-lifecycle
    O="$(mktemp -d)"
    rustc --edition=2021 -D warnings --crate-name native_lfs_wire --crate-type rlib "$W/lib.rs" -o "$O/libnative_lfs_wire.rlib"
    rustc --edition=2021 -D warnings --crate-name native_lfs_placement --crate-type rlib "$P/lib.rs" --extern native_lfs_wire="$O/libnative_lfs_wire.rlib" -L dependency="$O" -o "$O/libnative_lfs_placement.rlib"
    rustc --edition=2021 -D warnings --crate-name native_lfs_lifecycle --crate-type rlib "$R/lib.rs" --extern native_lfs_wire="$O/libnative_lfs_wire.rlib" --extern native_lfs_placement="$O/libnative_lfs_placement.rlib" -L dependency="$O" -o "$O/libnative_lfs_lifecycle.rlib"
    rustc --edition=2021 -D warnings --test "$R/tests.rs" --extern native_lfs_wire="$O/libnative_lfs_wire.rlib" --extern native_lfs_lifecycle="$O/libnative_lfs_lifecycle.rlib" -L dependency="$O" -o "$O/life-tests"
    "$O/life-tests"
    rustc --edition=2021 -D warnings "$R/trace.rs" --extern native_lfs_wire="$O/libnative_lfs_wire.rlib" --extern native_lfs_lifecycle="$O/libnative_lfs_lifecycle.rlib" -L dependency="$O" -o "$O/life-trace"
    python3 "$R/verify.py" --archive /path/to/SampleTinyNtfsVolume.zip --dfir /path/to/dfir_ntfs/LogFile.py --trace-bin "$O/life-trace"
