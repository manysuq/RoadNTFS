# Opt-in allocated ledger placement and conditional retirement

**Research only.** Follows #99's compact external complete-cohort authority.
This is two deliberately separate pieces of evidence: actual NTFS extent
ownership and conditional abstract retirement state transitions. No kernel
path, mount, raw block device, native SI new writer, Windows restart,
actual native root publication or performance benchmark is implemented.

## Placement options and selected scope

| Placement | Assessment |
|---|---|
| Previously unallocated cluster, spare boot area, unused-looking native journal bytes | Unsafe: not owned and can be reallocated; no documented native authority semantics. Rejected. |
| Native supported log records | Attractive for native interoperability, but #98/#99 still lack exact independently reachable native record coverage of untouched cohort bytes; do not invent operations or use padding. |
| NTFS ADS or special metadata attribute | Could be genuinely allocated, but still needs complete extent ownership, attribute identity, lifetime, non-overlap and Windows semantics; name/"hidden" status does not reserve it. Not chosen. |
| Separate external host file/device | Allocation could be managed by its host filesystem; requires durable cross-device identity and order, independent failure-domain handling, and Windows cannot see its authority during native replay. Separate opt-in design, not evaluated here. |
| **Preallocated ordinary NTFS file** | Can actually be allocated with proper native ownership and reread independently. Chosen for allocation proof; **only a possible Linux opt-in ledger**, not a Windows-native recovery format. |

The file must be created/allocated safely while the volume is exclusively
under provisioning control, through a supported filesystem allocator;
normal NTFS identity and allocation are independently verified again
after writing the enrollment header. No raw unallocated space, MFT or
LogFile reserved bytes are stolen. No general assumption about ordinary
NTFS devices lacking external writers is made.

## Actual independent NTFS allocation evidence

On the specifically authorized Pi5 research workspace, locally unpacked
official Arch Linux ARM package archives into a temporary research directory,
not installed and no sudo:

- `ntfsprogs 2026.11.30-1 aarch64`,
  SHA-256 `5ed4484299c8e015b4f737349f003f21c877b76b3db1b55d6a16c3ba5f3efdf8`.
- `libntfs-3g 2026.11.30-1 aarch64`,
  SHA-256 `3ef56f8b90c2a35ee5b16d95dfd2762073a04662fa414456c4570eb17d32f431`.

The HTTPS archives matched the package SHA-256 values reported by the
machine's existing read-only pacman sync metadata; no system package changes.
[NTFS-3G upstream](https://github.com/tuxera/ntfs-3g/) supplies mkntfs/ntfscp
and the independent read-only utility oracle. The runner does not fetch or
install these packages.

A newly created **64 MiB regular file**, not a device, is formatted with
mkntfs and populated using ntfscp with:

- root `/RoadNTFS-Authority-Lab`: 12,288 initialized/allocated logical bytes,
  unnamed nonresident uncompressed DATA, MFT FILE64, sequence 1, one
  hardlink; VCN0–2 → LCN8704–8706. First cluster immutable enrollment header,
  next two clusters separate 4 KiB authority slots.
- root `/Unrelated-Lab`: own unnamed nonresident DATA and a separate named
  nonresident `AltProof` stream, deliberately requiring full ADS census.

NTFS 3.1, 512-byte logical sectors, 4096-byte clusters/index blocks,
1024-byte FILE, 16,383 volume clusters. Independent Python raw parser checks
boot/backup, primary MFT bootstrap and actual MFT runlist, MFT bitmap and
all 66 initialized FILE records' IN_USE state, USA, identity, sequence and
attribute bounds, exact MFTMirr raw equality for the four mirrored records,
root $I30 index root/leaf, and every nonresident attribute of all 21 allocated
base FILE records, including nonresident indexes and named streams. This
bounded profile rejects attribute lists/extension records, unsupported
compression/sparse/encryption, unqualified holes (the single known system
$BadClus:$Bad zero-init hole is explicit), and overlapping/out-of-range
physical extents. **644 distinct owned clusters = exactly 644 volume-allocated
clusters**. Every ledger cluster has exactly one canonical owner, FILE64's
specific DATA attribute; all three are aligned and distinct logical 4 KiB
clusters. No guessed allocation or user-file overlap.

The actual independent native `ntfsls`, `ntfsinfo`, `ntfscluster` and
`ntfscat` agree on root identity, hardlinks, sizes, VCN/LCN layout, unique
extent owner and complete raw logical file bytes. `ntfscat` also returns
exactly the MFT and volume bitmap bytes independently parsed by Python.
Native volume info says clean NTFS3.1 and no restart page; the raw log is
all FF. The enrollment header is written via ntfscp to the existing file,
not by raw-sector modification. The runner reopens the image after native
write and repeats full mapping/ownership checks. It is an actual standard
NTFS **allocation** observation, not an actual mount or native active-LFS
SI transaction in this image. #97/#98/#99's separate Windows-origin
active LFS1.1 fixture must not be conflated with this blank-log image.

## Admission is stronger than valid allocation

A 4 KiB immutable ledger header binds SHA-256 of exact volume serial,
geometry, FILE identifier and sequence, parent/root name, DATA instance,
allocation size and ordered LCNs, plus random 32-byte enrollment nonce;
an external trusted opt-in enrollment record pins those fields, header
hash, nonce and independently established device identity. Header checksum
covers the entire unit. This is a conservative integrity binding, not
security against intentional full-volume rollback or spoofed enrollment.
A cloned volume with the same bytes presented under a different external
device identity refuses. Actual OS/hardware device identity enrollment
remains a separate prerequisite.

Independently proving allocated-file ownership does **not** prevent
file/volume mutation after admission. The actual generated file DACL is
Everyone full access. A separate generated one-byte fixture demonstrates
that flock rejects a second cooperative holder but an uncooperative process
can open and change that file while lock exists. An ACL or advisory lock
is not an exclusive writer lease.

For a real opt-in driver:

- Obtain and retain an actual device write exclusion/holder guarantee
  across aliases, partition/whole device, stacked devices, raw mappings
  and all other writers; never assume that a normal mount proves this.
  Upstream Linux [block/bdev.c v7.3.8](https://github.com/gregkh/linux/blob/v7.3.8/block/bdev.c#L892-L929)
  distinguishes restricted writers and has an explicit bypass when
  `bdev_allow_write_mounted` is set. Its [open path](https://github.com/gregkh/linux/blob/v7.3.8/block/bdev.c#L978-L1006)
  distinguishes holder claim and writer-access checks. Neither the actual
  effective host policy nor exclusion across arbitrary outside actors
  has been proved here. Local proof source SHA-256
  `97e09bac798ad49a51a0087007c4b5a774d2dd9aeeee0d9eeda9425632255542`.
- Reserve this FILE and its data extents for the authority engine, with
  no VFS bypass: no user write, mmap/writeback, unlink, truncate, rename,
  hardlink, ADS changes, reallocation/defrag or unsupported privileged
  raw access. Check allocation/mapping changes through the native owner.
  These exclusion tokens are explicit **synthetic input prerequisites**
  in the prototype, not implemented capabilities or proven kernel hooks.
- Require separately justified physical fault-domain separation of the
  header and two slots. 4 KiB logical cluster separation in this image
  does not establish a real physical atomic/failure unit, especially in
  stacked/translated devices. Unknown or larger than the modeled 4 KiB
  unit refuses; no destructive test was done.
- Normal admission here requires known clean volume, all-FF native log,
  pinned header, **both empty slots** for initial bootstrap and every
  exclusion prerequisite. A stale nonempty valid slot on a blank log
  refuses, not automatically enrolled. Active native logs/dirty mounts
  are not accepted by this placement prototype. Dirty normal RW remains
  refusal even if some external authority appears valid. Upstream
  [ntfs3 super.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/super.c#L1404-L1455)
  reads native flags and attempts log replay before its dirty/force gate;
  our opt-in external authority does not inherit that replay behavior.
  Source SHA-256
  `a221f1dade47f140912e0f5b48550010ce4a2f370c6a2be8f28851a87ea47d02`.

Twenty-six actual-image mutation/policy negative tests refuse: normal and
ADS extent aliases, unallocated ledger cluster, extra unowned allocated
cluster, inconsistent MFT bit/FILE, stale FILE sequence/root reference,
extra hardlinks, short initialized allocation, sparse flag, unknown
attribute-list use, wrong root entry, root/FILE USA damage, damaged header,
dirty flag, nonblank native log even if clean, stale valid slot on blank
log, foreign volume serial, physically legitimate non-overlapping
relocated ledger with correct allocation bitmap but stale external
enrollment, wrong opt-in/exclusion/device/fault-unit tokens, stale valid
header nonce. These are byte mutations of synthetic memory arrays only,
not runtime permission bypasses. Actual relocation passes full ownership
census before stale enrollment is refused.

## Two slots and retirement: where two-phase speed stops

The next model uses separate opaque 4 KiB slot envelopes with full-unit
checksum, generation/parity, enrolled header binding, parent slot digest,
home/anchor digest, and a 512-byte *synthetic stand-in* for #99 authority
payload. The root/home/tail images are explicit **abstract generation
tokens** (A and B have distinct copy identities), not any actual native LFS record or root format. The original
#99 independent cohort recovery and #98 reader proof are prerequisites,
not replaced with hashes of fictional native structures. Neither model
qualifies bootstrap on active native log or real Windows recovery.

For generation g, one current authority slot remains untouched. Before its
successor can be used:

1. Qualify retained native decision/terminal (first checked phase). If
   not complete, HOME is still exact OLD; inactive authority must still
   match its predecessor digest and roots cannot have advanced.
2. Publish exact HOME and new slot together in the checked second phase.
   Previous current slot is independent and retained. An invalid-checksum
   inactive slot can be treated solely as a replaceable destination
   **after** qualified independent native terminal and #99 exact cohort
   authority survive; it conveys no new authority and cannot be ACKed.
   A checksum-valid foreign/stale mismatch refuses. Do not rely on an
   oracle copy of a partially overwritten stale slot.
3. Separately require exact durable successor home/slot and advance the
   actual native restart lifecycle through independently justified root
   publication and all referenced dependency retention. This model
   conservatively serializes two abstract root updates: root A completes
   and is checked before B may advance. Until both expected root contexts
   become complete, preserve both slots and refuse slot reuse.
4. Only permit overwrite of prior slot in the **next** transaction after
   recomputing a separately qualified **native retirement certificate**
   over both actual retained roots, complete context/mapping, home,
   successor authority, reachable decision and durable dependency order.
   The test uses an explicit abstract certificate digest; it is **not**
   evidence that native restart roots have been produced or retired
   correctly. Do not clear the old slot merely because newer magic/USA,
   higher generation, new home, or one new root is readable.

Receipt gate separately requires exact new HOME and slot, successful modeled
tail/home/authority/final fence/readback/DATA receipts with no error. A
checkpoint pending after an ACK prevents the next generation's reuse;
it must not manufacture a previous ACK or allow an ordinary dirty RW
mount. Actual no-false-ACK hardware behavior still requires real tests.

Three full abstract alternating-slot transitions (g0→1→2→3) with retained
stale generations, no early slot erase. Per transition the independent
exact-byte status oracle enumerates:

| Ordered cut stage | Masks | OLD | REPAIR | CHECKPOINT_PENDING | REUSE_READY | REFUSE |
|---|---:|---:|---:|---:|---:|---:|
| Native decision only | 256 | 224 | 32 | 0 | 0 | 0 |
| HOME × inactive slot | 65536 | 0 | 64512 | 1024 | 0 | 0 |
| Abstract root A | 256 | 0 | 0 | 256 | 0 | 0 |
| Abstract root B (A complete) | 256 | 0 | 0 | 224 | 32 | 0 |

Counts are masks, not unique raw images. Identical exact-byte states
are deduplicated for recovery/receipt evaluation; all mask multiplicities
are independently counted. Total 198,912 ordered cut cases, no refusal
on the allowed abstract ordering and no premature reuse. Each complete
root/slot and appropriate provider digest must agree. Phase-2 masks ×
128 receipt states per transition represent 8,388,608 logical combinations;
unique raw combinations × 128 are actually evaluated (see JSON). Only
complete home+slot and success receipts ACK; zero false ACK. Negative cases
reject root before home, wrong root-copy identity, B before A, new slot before tail, checksum-valid
stale/foreign slots, active-slot overwrite, unlogged home corruption and
missing/stale independent retirement certificate. Invalid inactive slot
with intact predecessor/qualified decision may be repaired but never
reused or ACKed until complete. No actual native root producer, native
reboot or VFS mount.

## Measured allocation and I/O implications

Actual file allocation is three **4 KiB clusters = 12 KiB** before native
filesystem metadata overhead (the earlier logical 2×512B authority-slot
estimate cannot be treated as physically independent slots). This model
writes the whole 4 KiB inactive slot. Existing modeled SI native tail +
home are 8 KiB; the additional slot unit raises one operation's bytes to
12 KiB (+50%), not counting native log allocation, checkpoints, indexes,
full census, FUA/flush, device amplification or initial header allocation.
Physical storage may use larger actual fault domains; no actual I/O cost
or throughput comparison was measured on the synthetic regular file.

Critically, a two-slot steady-state loop cannot retire prior authority from
#99's terminal+home fence alone. If both root dependencies must be published
and independently fenced before the next generation, the serial bounded
plan has at least **four checked phase dependencies** from one start to
safe next generation (tail, HOME+slot, root A, root B), before any separate
ring/checkpoint prerequisites. Bootstrap adds its own prior authority
publication; native allocation/initial guard ordering is also unproved.
The current transaction can ACK after two modeled dependencies, but
sustained fsync throughput may be constrained by retirement. It is
misleading to claim a two-phase general native journal from the one
transaction proof. A larger opt-in ledger ring and amortized checkpoint
retirement might help, but allocator, free/reuse, ownership, context
retention and exact native LFS lifecycle need independent proof first.

**Stop.** Actual allocation of a dedicated file in this precise fixture is
proved; a production driver cannot rely on its ownership/exclusion or
retirement solely from this evidence. We need (i) actual Linux mount-time
writer exclusion and ledger inode/extent lifecycle, (ii) independently
qualified native new-root/checkpoint producer and restart/retirement proof
across the actual #97/#98 active profile, (iii) explicit opt-in user/product
dirty interoperability and clean-release contract. Neither this non-native
file nor its checksum is understood by Windows; external Windows access
while private dirty recovery is pending cannot be promised safe, and no
actual real-device/power-loss/Windows-native recovery is claimed. Do not
enable runtime path, remove dirty refusal, or alter main. All work was
on generated regular files in Pi5 workspace; desktop/VM untouched.

## Reproduce

Python 3 standard library, independently extracted pinned ntfsprogs tools
and libntfs-3g library directory. From repo root:

```sh
sh research/native-si-ledger-placement/run.sh /path/to/ntfs-tools/usr/bin /path/to/ntfs-tools/usr/lib
```

The runner creates a private temporary 64 MiB regular-file volume, no loop
or mount, native allocates files, independently verifies them, proves the
abstract slot protocol and compares deterministic JSON. No user/OS/private
capture data or executable third-party package is included in this branch.
