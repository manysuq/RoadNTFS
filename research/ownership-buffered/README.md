# Buffered ownership hand-off, deferred native MFT HOME (fixture only)

This is a second isolated experiment on top of `ownership-typed`, not a
production mount option. It instruments a disposable copy of the actual
RoadNTFS C VFS/Rust parser module. It admits exactly one 16 MiB, fully
initialized, nonresident, fixed allocated, single-linked `$DATA` file and
its pre-proven, independent reservation/control. It never uses the generic
physical-target redo engine or modifies the user's native disk. Raw access,
forced native mount, directory/namespace mutation, extension, truncate,
direct I/O, mmap, splice, ADS and non-target writes remain outside scope.

## Ordering, ownership and cache semantics

* Generic `write_begin`/`write_end` and `generic_perform_write` own normal
  pagecache acceptance, dirty accounting and throttling. An ordinary
  successful `pwrite` is **not** a durable write. The immutable capture
  occurs at the real `rntfs_buffered_writepages` entry, after obtaining the
  mount-owned WB batch lock, folio refs and writeback bits. Never wait on
  or invalidate folios under the mount writer mutex.
* Only logical `(MFT owner, sequence, offset, length)` and the exact batch
  folio identities are admitted. A pre-existing physical plan is **not**
  reused. A full capture directly borrows its immutable 4096-page buffer.
  A short/disjoint capture reconstructs untouched bytes from the current
  committed layout then overlays only the captured logical pages. Dirtied
  but uncaptured folios remain in VM for a later writeback group.
* The first admitted target inode is held by one bounded `igrab` until
  unmount. During ACTIVE, a lookup cannot instantiate a new parser from
  still-old native MFT. Every target fill checks parser epoch/physical
  direct mapping under `write_lock`. Prepare a new parser before issuing
  I/O. Only when DATA and the two ACTIVE selectors are stable, replace
  the mapping in place and advance the inode/mount epoch. No new allocation
  or fallible map construction between ACTIVE publication and that switch.
  End writeback only after durable ACTIVE, not after delayed HOME.
* While an epoch is active the native dirty guard remains set. The async
  worker holds `write_lock`, validates pinned identity/generation and
  performs exact MFT HOME, fence, CLEAN selector pair, then native guard
  clear. The next WB does the same drain synchronously before reusing the
  prior physical reservation. No overlapping ACTIVE epochs.
* Cold mount retains the independent typed descriptor, ownership scan,
  native guard and payload checks. Shadow bytes are immutable while the
  selected decision requires them. This is the prior per-transaction native
  guard, not a session-wide OPEN protocol. No coexistence with old fixed
  physical-target WAL and no native write between epochs.
* Shutdown first synchronizes dirty folios while admission is still open,
  then closes admission, joins the worker, drains pending HOME if healthy,
  and releases the inode pin before `kill_block_super`. Any WB/I/O error
  latches the mount and mapping error, prevents later success; after an
  ambiguous durable decision leave evidence for cold recovery, not retry.

## Reproduction and limits

Use the SDK/guest environment in `../ownership-swap/README.md`. Run
`python3 research/ownership-buffered/buffered_gate.py smoke` for a single
shared-group post-ACK cut. Run the same script without arguments for both
physical MFT layouts; `buffered_fault_gate.py` runs deterministic guest
blkdebug EIO cases. No host mounts, no real devices. The first shared-group
smoke has passed: 4096 pages / 128 members actual VFS WB, no added block
writes through ordinary full pwrite, fsync ACK under ACTIVE before native
HOME, exact close/drop-caches/reopen refault, abrupt VM cut, independent
exact ACTIVE raw image, RoadNTFS cold recovery and stock ntfs3 RO read.
The broader shared-MFT layout matrix also passed: loss of accepted but
un-fsynced dirty data leaves the entire seed unchanged; cut before
publication, delayed HOME cut, post-ACK first and second epochs, normal
background worker, and dirty unmount without explicit fsync. In split
layout, QEMU blkdebug real midpoint DATA EIO before ACK and second MFT
HOME-block EIO after ACK both from the worker and synchronous reuse
path all passed: no false later ACK, fail-latched operations, exact cold
abort/replay and native file data. The split expanded matrix and recheck
of the nondeprecated workqueue replacement are still running.
No throughput claim.

The tested process-termination cuts use QEMU `cache=none` regular images,
not all volatile storage failures. The separate blklogwrites stable/volatile
support can extend this. Current full-file ownership exchange is not
competitive for small writes: two dirty pages currently reconstruct and
write 16 MiB. It is also not a native Windows compatibility guarantee or
an ACL proof; reservation confidentiality is a separate native-provisioning
experiment in `ownership-typed`.

## Proposed next architectural experiment: range ownership, not tuning

For the preallocated two-extent lab, represent each VCN's committed owner
as a 4096-bit vector (0 = original target-side LCN, 1 = reservation-side
LCN). The canonical reservation maps the complementary bit at that VCN.
The typed descriptor carries old and new mask plus one nonempty delta
(the exact captured folio coverage), layout epoch and transaction sequence.
Require `new = old xor delta`, no out-of-range bits, no duplicate mapping,
full complementary allocation coverage, selected DATA digest over delta
in ascending logical order; derive physical payload/home addresses only
from immutable seed plus those canonical masks. All unrelated pages and
both allocation bitmaps remain unchanged. After cold replay, native reads
must return the same logical target plus complementary prior bytes. DATA
I/O is then exactly the changed pages (not a 16 MiB read-modify-write),
while MFT group/guard commit fences retain their original ordering.

This requires real signed-relative LCN mapping-pair generation with exact
attribute alignment, USA fixups, FILE `bytes_in_use`, zeroed padding and
unchanged other attributes. If runlist expansion exceeds available resident
record space, refuse before DATA (never overrun the MFT group). A future
shared typed `FIXED_ACTIVE` is a possible fallback when fragmented mapping
capacity is exhausted; one durable authority, not a second physical WAL
allowed to survive a layout transition. Cold auditing must prove every
run and both owner complements, not just verify CRC or global allocated
bits. A warm mount-owned ownership index/session OPEN guard can reduce
repeated validation only after correctness of that stronger authority is
proved. No claim that range exchange or warm OPEN is implemented here.
