# Ownership exchange: VFS and physical-MFT qualification plan

The first laboratory native layout tests were performed on raw regular-file images.
The next step below is deliberately separate from the shipping driver's modes.
`guest_swap_gate.py` creates a private regular 128 MiB scratch image, a literal
fixture anchor, and a disposable copy of the real RoadNTFS kernel module's
sources. It builds and runs this module only in QEMU/TCG. It does not patch the
original `vfs.c`, change defaults, mount the host filesystem, accept existing
disk images or produce a deployable module. The only writable inode in the
laboratory build is the specifically generated stream. Ordinary RoadNTFS
Rust cache construction and mapping validation, kernel VFS file operations
and buffer-head I/O are exercised. The persistence protocol itself is a small C test handler, not the
general Rust recovery implementation. The actual live group builder is
Rust, using RoadNTFS private checked Volume and MFT APIs.

## Physical metadata grouping

- Record size 1 KiB, cluster and physical block size 4 KiB, logical sector
  size 512 B. Fixtures intentionally place both FILE records in one physical
  MFT block or in different blocks. The control file's FILE record and its
  neighboring 4 KiB metadata group are immutable and physically separate.
- Coalesce changes by *physical MFT block*, not by FILE number. A single block
  can contain both changed records. Every byte of every neighboring record
  is part of the checked old/new group and exactly preserved.
- The laboratory anchor includes literal boot/geometry, immutable group
  templates, permitted finite generations, owner/sequence and physical
  extents. It is generated from a fresh trusted fixture. The mutable
  selectors carry generation and whole-payload CRC, not target addresses.
  They don't contain FILE records or allow arbitrary MFT writes.
- In a live transaction, the separate Rust group builder recomputes
  sorted, deduplicated physical MFT locations from the Volume geometry;
  reads the complete groups; checks both identities, independent one-link
  plain DATA mappings, size and disjointness; then patches reciprocal
  canonical signed mapping pairs and reseals USA in those same buffers.
  It re-decodes both updated mappings with the normal Rust parser. C checks
  the entire resulting group(s) and decoded target against the independent
  Python anchor before sending DATA and writes the actual Rust-generated
  bytes at HOME. Cold replay still has a fixture-only fixed template,
  not a generic dynamically encoded on-image descriptor.
- Write DATA to the privately reserved physical home, flush. Publish two
  independent 4 KiB ACTIVE records, flush. Drain complete checked MFT
  group(s), flush, then publish two independent CLEAN records and flush.
  Before reusing an old bank or former home, perform a warm guard and repair
  both latest CLEAN records. CRC convention matches the independent Python
  wire oracle; not cryptographic authentication.
- Recover from a selected ACTIVE only after checking all selected source
  bytes and every current group sector against either allowed old or new
  sector. Reject incoherent bystanders before any HOME. Recovery at this
  stage is a cold private mount operation; no foreign filesystem may
  access the half-published image. A selected group may contain temporarily
  aliased physical ownership on disk.
- With whole-overwrite 16 MiB and this fixed fixture, ideal logical writes
  comprise one 16 MiB payload, one or two 4 KiB HOME groups, and six 4 KiB
  decision writes (including previously selected CLEAN repair). The current
  implementation also does preflight full ownership audit and multiple
  flushes. This is a byte-count calculation, not measured throughput,
  write amplification on NAND, or a claim that one-copy is faster.

## Mapping-cache publication and lifetime

This restricted experiment serializes complete file read syscalls and all
mutating swap calls under the mount writer lock. It disables asynchronous
physical readahead, mmap, splice, direct/NOWAIT/HIPRI and xattr metadata
readers, namespace changes and all writes other than the exact whole-file
operation. Target and reservations have one verified link and no other
mutable aliases. Reservation/control are hidden by record identity in both
lookup and getdents; no native mount is allowed until CLEAN. Hidden
namespace is *not* an ACL. After transfer, the reservation owns the
old user bytes; production must prevent a less-privileged principal from
obtaining those bytes through ordinary native mount, hard links, alternate
streams, exports or backup APIs. If that requires clearing former home,
account for the additional write cost rather than keeping the one-copy
claim. This fixture has no such cross-OS privacy guarantee.

The test handler checks actual current mappings and volume ownership via
the existing Rust cache/parser and allocation bitmap validator. Fresh
future parser state is allocated and parsed from the dynamically derived,
independently attested decoded FILE postimage **before writing DATA**, and its full
physical range is checked. Old target cache folios are invalidated with
the invalidate lock while excluding all readers and before touching any
reserved bytes. Every physical read is synchronous; no old BIO survives
the reader's mount lock. Once the checked metadata group is drained and
CLEAN durable, copy the new plain cached-map content into the same owned
parser allocation. No additional fallible parser allocation is needed to publish
the new in-memory map after the decision. A media/metadata I/O failure
after mutation terminally latches writes/read admission instead of
offering old extents to users. Repeated reads through the original opened
FD and a concurrent reader plus explicit DONTNEED exercise both cached
and reloaded physical data. No claim is made for mmap or unconstrained
concurrent dirty writeback; those are explicitly excluded.

## Proposed integration path, not yet implemented

A real descriptor must encode independently reconstructed old/new
4 KiB group images instead of baking templates in a per-image module.
Identify the reserved pool and its control area using a physically
independent native anchor (no reliance on the mutable FILE record being
readable after a torn MFT update). Validate the exact union/partition of
LCNs, sequences, file metadata, all bystander bytes and allocation bitmap
from a canonical old or new metadata overlay, not from half-swapped homes.
Integrate with the native volume dirty flag before ACTIVE, and clear it
only after clean drainage; explicitly handle a dirty-only interrupted
admission. Native force mounts and Windows-native replay remain outside
the private protocol; dirty status alone is not exclusive access.

For real buffered writes, the existing folios contain the latest *logical*
data. The writeback copy is an immutable logical postimage. The current
buffered RoadNTFS code stores the parser pointer in a pending WB member
outside the mount writer lock, so the parser allocation must remain stable.
Only mutate its checked content under that lock; replan all physical
addresses under that lock from logical offsets (never use an old physical
plan from a different generation). The buffered fill path already takes
the same mutex after a folio lock. Do not introduce the opposite ordering
by waiting on target folio locks while holding that mutex in buffered mode.
Dirty folios must not be discarded. Pin the target inode across any
asynchronous ACTIVE phase, or overlay its MFT lookup, so an eviction /
re-instantiation cannot recover stale native mapping from un-drained
HOME. Serialize against existing fixed-home WAL, drain it before switching
modes, and guard every former-home reuse. Keep existing generic WAL as
the fall-back when map capacity, use of shared/fragmented clusters,
dynamic reservation, namespace permissions, alignment or other proof
conditions fail.

A mount-owned interval ownership index might replace repeating the full
MFT allocation scan for every qualifying extent change, but only if
initial validation is complete, allocations are immutable outside the
same serializer or tracked transactionally, and both metadata publication
and index updates are coherent with recovery. Test with fault injection
and independent canonical owner proof before optimizing/profiling.

Only after these changes are integrated and pass real guest write/fsync,
recovery recut, I/O-error, partial-range, and native handoff gates should
performance be compared with the generic full-data arena and ntfs3.
