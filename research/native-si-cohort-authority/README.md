# Compact cohort authority for the bounded native SI transaction

**Standalone conditional research, not a driver change.** This is a separate
experiment using the public synthetic #97 live native USB reference and exact
#98 generated SI/Forget tail and home variants. It addresses one specific
missing invariant: recovery must not be handed a trusted full OLD 4 KiB
cohort from an oracle after the crash. It does not assert native Windows
recovery, device atomicity, unrestricted NTFS compatibility, or throughput.

## Alternatives and why this one

The actually observed #97 UpdateResidentValue carries a 63-byte undo/redo
suffix (SI only), with native directly linked Forget at a durable tail
publication while home is OLD. That is not a full FILE, much less the
surrounding physical page. A concrete negative example here changes the
unchanged slack at byte 700 of neighbor FILE36. Both protected FILE states
pass the bounded structural/USA checks, and generating the native SI action
and tail for either yields **identical native journal bytes** but different
exact 4 KiB home outcomes. Therefore the native 63-byte record cannot
authenticate unchanged cohort bytes.

Options considered:

1. **Native supported records covering all required bytes.** Could a native
   full-image log action avoid separate authority? The pinned primary Linux
   [ntfs3 fslog.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c)
   parses UpdateResidentValue as a targeted attribute update, including the
   equal-size path. InitializeFileRecordSegment copies a bounded record range
   and has special FILE load/initialization and LSN semantics.
   UpdateNonresidentValue belongs to the distinct attribute-buffer path.
   Noop, Commit/Forget, table dumps and other skipped operations are not an
   independently validated opaque preimage store. These reader semantics
   do not establish that a native producer can validly emit such records as
   arbitrary 4 KiB backups of unrelated FILE neighbors. The #97 fixture has
   no such target transaction. Do not invent a native operation, overload
   padding, or treat a skipped action as a new authority format.
2. **Full checked external preimage.** A complete old 4096-byte array with
   generation, identity and checksum can reconstruct the entire cohort even
   if unchanged home bytes are lost, provided the preimage itself persists
   and the native decision remains qualified. With 512 bytes of binding
   information, two independently retained authority slots require at least
   2 × (4096 + 512) bytes of logical storage. Eagerly saving a new preimage
   immediately before the tail introduces a separate persistence phase.
   Pre-existing authority and rotating successor preimages may amortize that
   phase, but at the cost of 4608 more logical bytes per transaction.
3. **Sector-family reconstruction with compact pre-existing authority.**
   In the restricted whole-512-byte OLD/NEW-sector model, the native undo
   range, prior target LSN, three USA tuples and untouched raw home bytes
   suffice to *derive* a candidate full OLD array. A SHA-256 digest of the
   entire previously validated raw cohort proves equality conditional on
   collision resistance and a trusted authority lifecycle. Reconstruct NEW
   using the native decoded action, then explicitly require every observed
   sector to equal its OLD or NEW candidate. Now an arbitrary unlogged
   unchanged-byte corruption fails closed instead of being mistaken for a
   legitimate preimage. Does not recover arbitrary missing unchanged bytes.
   Chosen because its smaller write footprint and phase sharing allow a
   genuine bounded architectural speed opportunity without assuming a
   stronger device atomic unit or inventing a native log operation.

A pure reconstruction without the independent old digest is insufficient,
as the ambiguity witness demonstrates. USA success alone is also insufficient;
see actual native reused-USA mixed-sector counterexample in #98.

## Authority wire and contract

A **proposed Road-specific external authority**, NOT an on-disk NTFS format.
One 512-byte regular synthetic record includes:

| Offset | Meaning |
|---:|---|
| 0–23 | magic, version, record length, monotone generation |
| 24–71 | authority slot, selected tail slot, sector/cluster/FILE geometry, FILE36–38 identity, target FILE sequence and VCN/LCN |
| 72–105 | predecessor end LSN, old target FILE LSN, three exact USA tuples (tag plus both saved trailer words) |
| 106–111 | zero reserved |
| 112–143 | domain-separated boot/MFT mapping-input SHA-256 |
| 144–175 | domain-separated actual retained root + ring raw journal SHA-256 (excluding both mutable tails) |
| 176–207 | complete active predecessor-tail SHA-256 |
| 208–239 | complete inactive-tail predecessor SHA-256 |
| 240–271 | complete raw 4096-byte home cohort SHA-256 |
| 272–479 | zero reserved |
| 480–511 | SHA-256 of first 480 bytes |

SHA-256 is integrity against accidental corruption and a conditional equality
witness, not authentication against malicious rewriting or replay of an
entire older consistent volume. Trusted exclusive ownership and a durable
generation/root lifecycle are required. The fixture establishes an already
validated exact mapping/context; no generic allocation verification is
inferred from a hash. The model conservatively binds *all* retained raw
journal bytes (about 4.99 MB) once, not just its root headers. It is not a
proposal to rescan this much per hot-path fsync; production would need a
separate verified invariant to retain this authority across safe changes.

Node's `recover` takes context derived from actual raw boot/mapping/history
arrays, preceding authority, alternate authority, actual active tail,
observed inactive/new candidate tail, and current raw home. **No oracle OLD
or NEW page is an input to recovery.** It checks authority checksum, identity,
generation, mapping/history and active-tail binding. It validates fresh USA,
native record envelopes, exact SI/Forget fields and ordered LSNs; the separate
Python/DFIR reader checks both rooted walks and all referenced checkpoint
dependencies against #98. With a qualified decision, it overwrites only the
known mutable bytes in the observed raw home using the old USA trailer words,
target LSN and parsed undo suffix. Whole reconstructed OLD digest must
match the previously stored authority. The model validates exact FILEs,
applies redo, regenerates USA, and checks each original observed sector is
one of the two exact arrays. The successor authority is computed, not supplied.

No selected new decision: exact matching OLD home and unchanged empty
alternate slot are required; invalid candidate tail is independently known
to fall back to the predecessor on the #98 sector family. Complete new
decision: exact OLD/NEW-sector family and either empty or exactly expected
successor authority. Bad checksum, foreign complete alternate, missing old
authority, root/mapping mismatch, unknown corruption or wrong dependency
ordering refuse. A torn sub-sector successor authority is not silently
accepted; this experiment guarantees only whole 512-byte sector states.

## Persistence plan and quantitative cost

A pre-existing OLD authority is durably established for the current checked
cohort, bound to active predecessor tail, mappings and retained history.
Bootstrap/resumption of an untracked cohort therefore requires its own
successful checked authority publication before the transaction. This is
not free or silently implied by a native record.

For **one proven transition** with that pre-existing authority:

1. Publish new native SI+Forget tail and complete its checked durability
   receipt. Preserve authority slot0, roots and active predecessor.
2. Publish exact home AND next authority in inactive slot1, complete the
   same checked durability barrier for both. Do not overwrite slot0 in this
   phase. After a crash, slot0 still reconstructs exact new postimage even if
   one of those two writes is missing/partial. The exact successor binds
   new home and the swapped active/inactive tail identities; a fresh
   process verifies it.

No ACK unless the exact NEW and successor authority are verified and all
modeled receipts (tail, home, authority, final fence, readback, and any
separate application DATA obligation) succeed without error. A durable
postimage may exist without ACK if an error occurred. Recovery completion
does not manufacture an original ACK. Do not retire slot0 before the proper
later epoch/root protocol is separately proved.

Under the modeled 512-byte logical writes, an existing 4096-byte tail +
4096-byte home are 8192 bytes; compact authority adds 512 bytes, total 8704
(+6.25%). Full external preimage plus binding adds 4608 bytes, total 12800
(+56.25%). Dedicated two compact slots cost 1024 logical bytes versus
9216 for two full preimage slots; if permanently dedicated to every 4 KiB
metadata cohort this is 25% metadata-space overhead even with compact
slots. A bounded reusable authority ledger would need its own safe index,
allocation and reclamation protocol. Real physical 4 KiB atomic/fault
domains could require separate 4 KiB extents per slot, making each
authority update at least a 4 KiB write; do not pack two slots into the
same real physical fault domain and assume independence. Actual device I/O
amplification, journal allocation, mapping and flush/FUA cost are not measured.

There are two **modeled checked phase dependencies** for this one transition,
one extra initial authority phase for bootstrap, and one additional logical
write in phase 2. This is not a generalized claim of two drive flushes or a
complete reusable steady-state lifecycle. A successor anchor is proved;
the next log append, checkpoint/retirement and exclusive storage placement
are still unresolved. If authority must be minted afresh per fsync, it is
three phases, not two.

## Independent tests

All three existing #98 synthetic deltas are recreated byte-for-byte against
committed tail/home SHA hashes; their actual generated SI/Forget transactions
are independently read from both #97 restart roots. Python uses independent
struct packing and hashlib to encode the authority record, and exact
expected raw old/new arrays as the oracle. Node's codec/reconstruction uses
the standard crypto library for hashes. Every compared authority byte,
full home result and decision is checked.

Results *per variant* (mask counts, some exact raw arrays repeat):

| Test | Result |
|---|---:|
| All tail × HOME × alternate authority masks | 131072 |
| OLD / REPAIR / NEW / REFUSE | 1020 / 508 / 4 / 129540 |
| Ordered phase-dependency cuts (duplicate boundary included) | 768 |
| OLD / REPAIR / NEW / REFUSE under legal order | 255 / 509 / 4 / **0** |
| Repeated repair interruptions | 262144 |
| REPAIR / NEW / REFUSE | 227152 / 34992 / **0** |
| Phase-2 masks × receipt combinations | 65536 |
| ACK with all receipts and exact complete bytes | 4 equivalent full-home masks |
| False ACK | **0** |

For each variant all 4096 single-byte bit flips of the exact NEW home,
512 old-authority bit flips, and 512 successor-authority bit flips are
refused. Further negative gates include missing prior authority, corrupt
predecessor, changed retained history/mapping, stale valid-checksum
generation, foreign valid-checksum OLD/NEW authority, order reversal,
different valid FILE cohort with same SI action, valid USA wrong opcode.
Ten independent restart processes per variant receive only files
representing persisted raw state, no test/oracle full OLD or NEW copy,
and reconstruct/refuse as independently expected, including repeated
interrupted redo. This does not claim machine-checked formal verification
or statistical reliability; exact finite proof of modeled states only.
See `results.json`.

## Remaining blocker / next exact evidence

The proposed compact record is external/non-native. It is **not** authorized
to put arbitrary bytes into NTFS reserved/unused space, raw sectors, native
LFS padding, or a separately allocated NTFS file without proving ownership,
mapping and allocation/recovery lifecycle. Native Windows would not know
this authority format. If the goal is transparent Windows interoperability
even during dirty recovery, this is a blocker; global dirty refusal remains.
An opt-in private authority ledger with native allocation, exclusive lifetime
and a safe clean interoperability boundary is another possible architecture
but requires explicit product design and independent validation. We have
not tested actual Windows replay.

For a **native-only** alternative, the missing exact evidence is a target
4 KiB cluster/1 KiB FILE active LFS1.1 fixture with an actual supported
native write sequence providing sufficient independently reconstructable
OLD/NEW bytes for all touched target and neighbor FILE portions of a 4 KiB
cohort, verified from both retained roots before home, with corresponding
exact home and real restart replay. An isolated authorized synthetic
secondary virtual volume could supply that in a future dedicated session.
Do not infer this from opcode existence or #97's SI fragment or run it here.

Observed profile remains fixed guest-visible USB 512/512 and Quick
removal, actual QEMU/NBD FUA/FLUSH with backend successful fdatasync.
The bounded old/new-sector cuts are conditional and not proof of SATA,
SSD power-loss persistence, within-sector tearing, read errors or missing
media recovery. Arbitrary corruption in bytes we cannot reconstruct is
refused, not repaired. Original durable obligations and dirty refusal
remain unchanged. No production code, runtime mount/write, desktop/VM,
physical disk or main changes.

## Reproduce

Node.js (standard fs/crypto, no package install), Python 3 (standard
library), and exact SHA-pinned DFIR and Linux fslog.c sources documented
in [#97](../native-live-si-reference/README.md). Run from the repository root:

```sh
sh research/native-si-cohort-authority/run.sh /path/LogFile.py /path/fslog.c
```

This loads only repository synthetic fixture bytes, creates temporary
regular-file arrays, runs independent oracles, and requires exact equality
with deterministic results. It neither downloads sources nor mounts or
writes any disk device. Published package contains source and numerical
results only.
