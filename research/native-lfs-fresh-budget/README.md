# Native LFS producer evidence and sealed-page capacity prerequisite

Stacked on #78. This is a separate **research-only geometry envelope**, not a
journal writer or a new Standard contract. No RoadNTFS kernel path is changed.
Neither the new evidence nor a successful budget permits publication, retirement,
bootstrap, volume dirty-bit changes, clean close, or native recovery.

## Sources: producer evidence vs format evidence

* The author of the independent DFIR NTFS parser, Maxim Suhanov, describes
  actual LFS v1.1 packed log-page updates and the different v2.0 scheme in
  [How the $LogFile works (2019)](https://dfir.ru/2019/02/16/how-the-logfile-works/).
  Retain the former partial-page snapshot in one special slot while writing
  the new snapshot in the other; when the current snapshot must be relocated,
  promote it into the circular area before reusing special space. This is a
  producer-side ordering relationship, not just a recovery-side conversion.
  It does not specify which concrete storage completion constitutes durability.
* The [linux-ntfs format notes](https://flatcap.github.io/linux-ntfs/ntfs/files/logfile.html)
  separately describe first/last packed-page copies and identical restart
  copies after orderly NTFS 5.1 shutdown. They do not describe the complete
  writer sequence.
* Microsoft [US6035379A](https://patents.google.com/patent/US6035379A/en),
  background section, confirms logging ahead of NTFS metadata changes and the
  need to distinguish redo/undo. The patent's own claimed shadow-copy
  transaction table is a different mechanism, not the native LFS protocol.

A substantive *implemented producer* is the independent MIT-licensed Slate
NTFS project at commit
[579dfebe45d0e34514d92576ad2a4da9b04a46df](https://github.com/NullMagic2/slate-ntfs/tree/579dfebe45d0e34514d92576ad2a4da9b04a46df).
[License](https://github.com/NullMagic2/slate-ntfs/blob/579dfebe45d0e34514d92576ad2a4da9b04a46df/LICENSE).
Its [journal reservation](https://github.com/NullMagic2/slate-ntfs/blob/579dfebe45d0e34514d92576ad2a4da9b04a46df/src/engine/journal.rs),
[metadata checkpoint](https://github.com/NullMagic2/slate-ntfs/blob/579dfebe45d0e34514d92576ad2a4da9b04a46df/src/engine/metadata_tx.rs)
and [resident session/dual-root publication](https://github.com/NullMagic2/slate-ntfs/blob/579dfebe45d0e34514d92576ad2a4da9b04a46df/src/engine/resident_writer.rs)
contain actual backend writes and flushes, not only serialization:
this implementation reserves independent pages and checkpoint capacity,
ensures stable log completion before committed home images are written,
completes home/mirror flush before the new checkpoint, flushes the latter,
and issues two independently flushed restart writes (second offset first).
Its close path also handles the on-volume dirty indication via a transaction.

That is **evidence of an implemented design, not a normative Windows
specification**. Slate uses a v1.1 profile with empty checkpoints and a reduced
64-byte payload; #75's Windows-created v1.1 sample instead has 112-byte
checkpoint payloads, distinct active roots and live tail references. The
Slate explicit Commit path is not a substitute for the native SI/Forget/CLR
chains found in #75. Neither its bootstrap/clean reset nor its root order is
adopted. The [Slate README](https://github.com/NullMagic2/slate-ntfs/blob/579dfebe45d0e34514d92576ad2a4da9b04a46df/README.md)
marks maturity experimental; [rust-fs-ntfs external validation tracker #1591](https://github.com/antimatter-studios/rust-fs-ntfs/issues/1591)
reports some clean native checker results but also outstanding per-scenario
validation. Such clean reports don't demonstrate native restart selection or
redo/undo of this specific nonempty SI transaction.

The [rust-fs-ntfs native-record effort](https://github.com/antimatter-studios/rust-fs-ntfs/issues/581)
identified the Slate implementation; its own record-writer work documents
the more limited in-memory, captured-record approach. [Current feature status](https://github.com/antimatter-studios/rust-fs-ntfs/blob/main/docs/features.md).
No external code, image, test or implementation was copied into this repository.
Only the open producer source and technical publications were read; no
external writer was executed. No licensed, isolated Windows-native clean
before/after SI sample with ordered producer transitions was found.

SHA256 of independently read pinned files (not vendored):
```
553c34aabda1d996b35f0a321ff20745beee53001cfa039638973d7bcb4cde39  LICENSE
fa7ee5360d3464759bf2f46c05eebf3d75925c4776c0e816670781885928c0b2  README.md
7ac55b05b7c284e38283c16607cce10965cb10539126971e7c77b3e2af59454d  src/engine/journal.rs
400658de0ee77bab3a7054a076d163c3b9dba02c186006043de21b9f1e7a3019  src/engine/metadata_tx.rs
c7e705ee7263c0859122761ffca1190d5629afd01d1db258cc22ebbc86cae496  src/engine/resident_writer.rs
```

## Candidate bounded lifecycle and explicit blockers

The proposed registered SI writer would be serialized and initially narrow:
unchanged allocated existing-file layout, one exact SI resident patch, no new
allocations, no multi-inode changes. Native handling of ancillary metadata
(e.g. USN, FILE header LSN and mirror obligations) must remain explicit rather
than assuming timestamp bytes are the sole changed region.

1. Admit only independently verified geometry, known client and generation,
   stable history and complete retained root dependencies. If packed history
   still lives exclusively in a tail slot, choosing a new page in the ring
   does not itself make that history traversable. Resolve that before appending.
   Actual initialization of an empty/mkfs journal remains unproved.
2. Before admitting the SI change, obtain a conservative capacity envelope
   including intent, transaction-decision allowance, rollback allowance and
   checkpoint space. No live partial page is rewritten by the proposed
   fresh-page route. Pack records only while constructing a *single* fresh
   page; neither forward progress nor reserved capacity releases either root.
   The new code checks only this arithmetic prerequisite.
3. Before any home metadata write, a real LFS producer must establish durable,
   native-recoverable SI redo/undo records and the appropriate transaction
   decision/link state. DATA durability for acknowledged fsync remains part
   of Standard. The actual native decision/Forget/CLR handling, client/open
   attribute state and redo/undo dependencies are not resolved.
4. Only after durable home/mirror and dependent metadata can checkpoint
   publication be considered; encode native current checkpoint/table/oldest
   relationships. No assumed empty checkpoint or skipping table records.
5. The proposed new checkpoint must be stable before any restart root
   references it. Do not retire the old root's dependencies until *both*
   selected root histories and their native durability protocol are accounted
   for. The observed Slate two-root order is not promoted to a universal rule.
6. Clean shutdown requires a verified native relationship between last
   transaction, checkpoint, volume indication and restart flags. No action
   in this module implements it, even for an apparently empty history.

An append route that seals every phase potentially avoids rewriting a
previous partial page. It trades page traffic for simpler retention. Whether
a native reader follows a sealed partial page into a subsequent page without
the packed-tail sequence remains to be demonstrated for the RoadNTFS profile.
The #75 native snapshot specifically does not demonstrate this route. Thus all
#78 publication blockers remain intact. This is not a promised fast route
nor a flush-count estimate.

## New pure prerequisite

`estimate()` uses the independently implemented #77 placement and retention.
It admits only four explicitly nonempty, single-fresh-page groups of opaque
client payload lengths. It compares a three-page normal budget with a
pessimistic four-page escrow budget; packing is permitted *within* a group
before publication. The additional page represents capacity against a
separately bounded rollback contingency, not an instruction to roll back a
committed record. The ordinary checkpoint is adjacent to its ordinary
predecessor; there is no written hole. The escrow branch is a capacity
upper-bound calculation, not an execution trace. No successful result is a
native record, a state transition, a reservation lease, or safe reuse.
If the proved native sequence requires more than one page per group, this
profile refuses rather than omitting a record. Retention and LSN arithmetic
are delegated to #77, including circular wrap; no frontier is advanced.

Test plan: standalone rustc with no new dependencies. Check near-full versus
normal-only capacity, both-root and additional-dependency retention, wrap,
single-phase record packing limits, required groups, exhaustive small-ring
capacity oracle. Actual results will be appended after cloud-only tests.

## Exact missing reference

A licensed controlled Windows-created **regular-file** NTFS image lineage
with 4KiB clusters/1KiB FILE records is needed, after each orderly native phase:
initialization of recoverable log, file SI update with before/after raw
FILE/$LogFile and known timestamp values, explicit fsync and clean close;
include both restart copies, circular and tail pages, FILE LSN and USN state.
Ordinary phase reference alone is necessary but not a durability proof.
A documented native producer order or independently verified ordinary
reference of the sealed-partial-page route is separately required. No future
writer should be enabled just from our static sample or another project's
implementation. Bootstrap, native terminal semantics, durability, and
reclamation/close remain unresolved. No active writer, mount, replay or
fault/cut testing is part of this work.

## Cloud-only results

At source commit 656dc8a, host Debian rustc 1.85.1, standalone no_std
wire/placement/budget libraries and test binary built with edition 2021 and
-D warnings. All six tests passed (0.02s unit execution). The independent
capacity oracle covered 1,705 retained intervals; direct cases verified:
three otherwise sufficient pages refuse due to escrow; four pages fit
exactly with zero spare; successful wrap preserves both root histories;
an extra older unresolved record denies capacity; oversized/zero/missing
phase declarations refuse. None of these tests interprets an LFS record as
durable or exercises any storage backend. No timing comparison to the driver
is meaningful for this geometry-only module.

## Native reference acquisition preflight

The official [Windows Server 2025 Evaluation Center](https://www.microsoft.com/en-us/evalcenter/evaluate-windows-server-2025)
offers a time-limited 180-day evaluation. Its normal download action
redirected to Microsoft's trial registration form, which requires completing
the form before acquisition. The former [Windows developer VM download page](https://developer.microsoft.com/en-us/windows/downloads/virtual-machines/)
now redirects to general developer documentation, not a VM image.
No licensed installation media was obtained; no registration was submitted.
The lab currently has no hardware-accelerated guest virtualization exposed,
no installed QEMU binary, about 9 GiB available memory and 19 GiB free
physical workspace storage. Microsoft's [hardware requirements](https://learn.microsoft.com/en-us/windows-server/get-started/hardware-requirements?pivots=windows-server-2025)
specify at least 32 GB guest system-disk capacity. Thin provisioning might
suffice for an evaluation but was not measured. The run stopped before VM
creation because lawful media acquisition needs a registration step.
No actual native snapshots, trace, or further writer evidence were produced.
