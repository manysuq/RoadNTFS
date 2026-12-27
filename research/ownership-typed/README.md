# Typed ownership ledger and native dirty guard (laboratory only)

This is a new bounded experiment stacked on the earlier whole-extent
ownership VFS proof, not a feature enabled in the normal module. The
runner creates a new 128 MiB regular synthetic NTFS image, copies the
real RoadNTFS kernel sources to a disposable directory, injects only its
fixture-specific C/Rust functions, and boots that module in QEMU. It
does not consume an existing disk image, load a module on the host,
or modify the earlier qualified experiment.

## Typed control area and independent replay witness

The private control file has a dedicated immutable FILE-record group
and one contiguous extent, 22 × 4 KiB. Four 4 KiB selector blocks
(two copies per generation bank) precede two 9-block descriptor banks.
Descriptor bank is attempt parity, selector bank is sequence parity.
An attempt ID is independent from committed mapping epoch: aborting a
GUARD does not advance logical ownership.

Descriptor header (`RNSWDS02`) has version/type, guard sequence,
attempt ID, original committed epoch, exact payload CRC32, physical
MFT group count/locations, owner IDs/FILE sequences, two permitted
DATA ranges, native guard group locations, control extent and sizes.
The remaining eight blocks hold complete old/new MFT group images
(two slots each, unused slots zero), clean/dirty primary MFT group,
clean/dirty MFTMirr group. The marker (`RNSW4K02`) binds the entire
nine-block descriptor CRC, exact attempt/epoch and typed state;
its own record is fully checksummed and has canonical zero padding.
All CRCs are accidental-corruption detection, not cryptographic
authentication or support for arbitrary malicious media.

Only the original volume identity, exact initial owner records and
neighbor groups, control record/extent, two allowed original ranges
and original native guard groups are independently compiled fixture
facts. No future record images or runtime decision in the module.
The actual Rust MFT builder derives reciprocal full-run exchange and
USA fixups from checked mounted metadata. An independent canonical
generation constructor derives permissible old/new group bytes directly
from the initial witness and committed epoch. It validates complete
descriptor contents, locators, unchanged bystanders, record identities,
runlists and native guard images **even if all mutable CRCs were
recomputed**. Host Python independently constructs every expected raw
group/header/selector and compares the interrupted and repaired image.

## Ordered protocol (synchronous lab version)

1. Stabilize the selected terminal decision, validate it and the exact
   clean guard, and compute/allocate all future mapping state before
   starting. Write the new nine-block descriptor to *the other
   descriptor bank*. The prior selected CLEAN still names its own
   descriptor. Flush descriptor.
2. Publish GUARD pair and fence. Both primary $Volume record and
   the independent $MFTMirr record are changed inside complete 4 KiB
   group writes, using valid USA, and fenced **before** modifying shadow
   DATA. No changed main FILE HOME yet.
3. Write only the new 16 MiB DATA into the private reservation. Fence,
   then publish ACTIVE pair and fence. A GUARD interruption may leave
   partial or complete unselected new bytes in the hidden reservation;
   recovery always keeps the old visible file, does not verify/select
   the new payload, and publishes CLEAN_OLD before clearing guard.
4. ACTIVE replay verifies selected payload CRC, exact independent
   descriptor and canonical ownership/bitmap view before writing any
   HOME. Write full MFT groups from descriptor, flush and verify them.
   Publish CLEAN_NEW pair and flush **before** restoring the original
   native clean primary and mirror group images. Fence both restored
   groups. A terminal CLEAN may still have partially cleared native
   guard, but HOME is already resolved; recovery only validates/clears
   guard, does not process a stale ACTIVE as the current transaction.
5. The current lab pwrite returns only after all of the above; not yet
   buffered/early ACK. Normal native RW is tested to refuse a separate
   fully dirty ACTIVE copy without force; native clean handoff is a
   separate read-only stock ntfs3 guest. Dirty guard is advisory to
   normal native policy, not hardware exclusion, not Windows-native
   log replay, not an assurance against force mounts/administrator/raw
   read.

Torn guard/HOME support here is an old/new 512-byte logical-sector
mixture, not arbitrary corruption of unrelated metadata. Descriptor,
selector, selected DATA or unexpected bystander corruption refuses
before replay. All readers are serialized in this strict laboratory
build; no direct/mmap/splice/namespace mutation.

**Repair invariant.** A bounded independent model exposed the hazard of
rewriting both healthy latest replicas just to "warm repair": if both
writes tear to CRC-invalid bytes, latest can disappear. After a
reliable warm flush, read/validate selected state and repair only the
missing copy while keeping the surviving one untouched. Fence, check
both. Do this after complete selected descriptor/data/owner validation
and before any HOME/guard write or descriptor-bank reuse. A hard
device read EIO is still conservative fail-closed; a readable sector
with invalid CRC is the single-erasure case tested. Both failed twins
or lying flush are not promised.

## Canonical native ownership proof

The cold Rust validator constructs a complete selected logical MFT
view: old or new target/scratch group images overlay torn live groups;
the clean primary guard group overlays temporarily dirty record 3.
All other initialized FILE records are read/check-fixed from media.
It checks both the MFT allocated-record bitmap and volume allocation
bitmap, exact identities and one-link plain fully initialized unnamed
DATA owners, and checks every nonresident attribute against protected
physical ranges. These include target, scratch, control data,
deduplicated target MFT groups, native dirty and mirror groups, control
FILE group and both allocation bitmap extents. Every protected range
must have precisely its asserted native owner and no overlap with
other attributes, plus allocated bits. Actual negative tests add a
third native FILE record with a coherent aliased run, or clear a
selected extent bit / owner MFT bit; whole failed image hash must
remain unchanged. Cold mixed HOME cannot be validated by inspecting
the torn target inode alone.

The fixture still uses a special fixed reserve and control identity;
it is not a general allocator, attribute-list engine or permission
implementation. Whole target bytes move once; extra descriptor and
native guard writes/fences are counted, but optimization metrics
must not be stated from this correctness gate.

## Reservation confidentiality, separate actual native probe

The private lab driver excludes reserve/control by record identity in
lookup and directory enumeration and forbids aliases/namespace mutation.
After a swap, reservation physically contains previous user bytes.
A normal hidden filename is **not** a privacy boundary, including clean
native handoff or cancellation of a prepared shadow.

`native_reservation_gate.py` tests a separate synthetic image in stock
Linux ntfs3. Create files natively (extended STANDARD_INFORMATION
with security ID, unlike old 48-byte-SI ntfscp files), private
directory uid0/gid0 mode 0700, target 0644, reserve/control 0600. Set
literal self-relative protected native DACL on directory and both
files, allowing only SYSTEM/Administrators. The actual probe saw all
three descriptors persist byte-for-byte across read-only remount;
ordinary uid/gid 65534 could read target and received EACCES for
reserve/control under both the ACL and ordinary default root-owned
mount policies. Older ntfscp-created files rejected the same native
descriptor xattr, motivating native provisioning. This demonstrates
persistent native SD and two particular Linux nonprivileged access
policies. It does NOT prove Windows authorization, backup/admin/raw
privacy, force/alternate mount policies or a secure cross-OS native
handoff for the separate typed swap image. Production provisioning must
bind and revalidate the reserved directory/file security descriptors,
reject aliases, and qualify independent mount policies (or switch to
free extent COW with safe initialization before native allocation
exposure). Source context: [Linux ntfs3 predefined xattrs](https://github.com/torvalds/linux/blob/master/Documentation/filesystems/ntfs3.rst)
and [Linux NTFS3 xattr implementation](https://github.com/torvalds/linux/blob/master/fs/ntfs3/xattr.c).

## Status and next architecture

Independent crash oracle: 290 generated phase cuts, 5,377 recovery
recuts, 580 single CRC erasures and a cancelled attempt; the negative
simultaneous healthy-replica rewriting control is refused. Final actual
kernel qualification passed **both physical MFT layouts** (shared and
split groups): 11 ordered phase cuts each, recovery recut and replica
repair recut each, post-ACK single selected CRC-erasure restoration,
stock ntfs3 dirty RW refusal with whole-image hash unchanged, six
independent negative cases each (payload corruption, recomputed locator
and postimage CRCs, unrelated FILE ownership alias, clear volume extent
bit, clear MFT owner bit), torn HOME sectors, cancelled GUARD retry and
exact stock ntfs3 clean read-only target/reserve. Independent Python raw
oracle compared complete selected descriptors/markers, native guards,
owner groups, unchanged bystanders and allocation bitmaps. These are
QEMU process cuts using `cache=none` regular images and actual cold
filesystem remounts; not all volatile-media failures, not performance or
production qualification. The separate native ACL gate is also complete.

For real buffered/async integration preserve the distinction between
ACTIVE payload obligations and CLEAN resolved layout; a stable CLEAN
payload CRC must not become a permanent rejection of later lawful
fixed-home updates. Keep one typed replay authority and explicit
layout epoch, not two independent journals. A session-scoped durable
OPEN/dirty guard can avoid per-epoch dirty+clean fences without weakening
DATA/ACTIVE/HOME fences: must define foreign dirty refusal, pre-OPEN /
CLOSE recuts and native gating first. For high-throughput buffered WB
retain an immutable logical folio snapshot, current validated mapping
generation, mount-owned ownership index (immutable namespace or
transactionally updated), and pin the target inode while ACTIVE HOME
is still old. A full captured logical range is a direct one-copy shadow;
partial captured dirty ranges require proved correct missing bytes
from the latest durable map, a bounded partial-range ownership swap,
or a typed strict-WAL fallback. Never discard newer dirty folios or
wait for a target folio while holding the mount-wide writer mutex
(buffered fill takes folio then mutex). Quiesce/pin old physical
readers before any former-home recycling. A clean unmount must finish
accepted dirty WB, retire ACTIVE and close the guard. On uncertain
I/O fail closed, keep recoverable on-media state, and stop write
admission. No parity or production usage claim yet.
