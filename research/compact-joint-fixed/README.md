# Fixed and ownership-exchange writes under one compact native authority

**Experimental ordinary lifecycle only.** This new version uses private,
newly generated 128 MiB regular disk images, a 16 MiB NTFS target, a
256 KiB independently owned reserve, and an 88 KiB preallocated manifest
file. It is not installable on arbitrary volumes and is never used on host
devices. It does not interpret #28/S-only or #31/F-only bytes as its own.

## Why a fixed write is not a second, hidden filesystem

A successful compact exchange determines both which physical pages belong
to the native file *and what data its selected generation contains*. Simply
running ordinary generic redo on the currently selected R[j] would leave
the compact D's existing full-target digest stale. A subsequent cold
mount could no longer distinguish user updates from unexplained data.

Here both ordinary buffered S and fixed O_DSYNC F publish **one chain of
D generations** and share exactly the same H session guard and C native
checkpoint. S transitions retain #28's selected target/reserve maps;
F sets `(first, pages)` on D, preserves the map exactly, and advances the
same logical epoch and full-target checksum. An F may cover one or two
actual native target pages, including short, unaligned writes. Its
payload alternates between two five-page positions in the unused last ten
pages of the *same* private control file. D binds the complete canonical
header and exact OLD + NEW pages; it contains no externally supplied
physical destinations. Each affected target VCN is checked against the
real live and next native FILE parser, including when that VCN currently
owns a scratch page rather than its original cluster.

Under the existing locking order F finishes earlier accepted writeback,
checks its errors, retires S to native if necessary, observes the active
D, checks both full native FILEs and their allocation census, and verifies
full native OLD against the selected per-page checksum. It updates the
same whole-target checksum vector as S. Its order is WAL + fence, D +
fence, native DATA + fence, both canonical native FILEs + fence, then C +
fence. The native FILE update is real even on an unchanged runlist: their
canonical update sequence advances with this prototype's selected epoch.
Return is after the checked native checkpoint, not a cheap early ACK.
After F, S works from the new full logical checksum and can exchange the
same VCN back or bind another one. The range invalidation cannot evict
unrelated clean pagecache. Exact reference comparison is part of the gate.

This explicit O_DSYNC-vs-buffered dispatch is a protocol test, not yet an
automatic best-path chooser, a near-ntfs3 benchmark or a deployment.
A cold selected F with a cursor behind D is currently a **read-only
refusal** (no recovery or attempted data edit). Claims are restricted to
ordinary successful writes, clean remount and stock read; no device-loss
or torn-persistence qualification is implied. The control file is private
and inaccessible through normal user paths.

Reproduce `normal.py` (split native MFT records) or `normal.py --shared` in
the private pinned QEMU setup. It takes no external image, drive or offset.

## Completed on real guest, split-MFT geometry

Eight actual writes under the common authority: `S F F | S F F S F` in
two writer sessions, with a cold no-edit mount after each. S writes moved
two nonadjacent pages. F touched selected reserve-backed and original DATA,
crossed a 4 KiB boundary, and updated the final byte at EOF. After each
acknowledgment the existing independent reader compared all 16 MiB. An
independent encoder reconstructed the entire final 128 MiB image exactly:
both full updated FILE records; physical DATA in both extents; all H/D/C
replicas, both F WAL payloads and untouched slot tails; unchanged bitmap,
mirrors and unrelated sectors. Off-volume ntfscat and stock ntfs3 RO
confirmed both complete files. Target SHA-256:
`fd0fa81547c89fd1740ca366e4bada65b957f5dcd706d3016f32049b6144a591`.
This converts a formerly independent fixed-redo validation into an actual
shared-generation **ordinary** writer, not a production or loss guarantee.

## Two live application writers
`concurrent.py` opened a buffered and a synchronous writer on the same inode.
Twelve barrier-released pairs wrote disjoint pages per pair; partial fixed
writes repeatedly touched a page selected by a buffered change in an earlier
pair. After each pair a retained reader refaulted and checked both *entire*
pages. The observed 24 decisions were S/F repeated (not all possible
schedules), then a real cold mount and stock ntfs3 saw both expected complete
files. The native volume outside the control file was independently matched;
the active control generation, ownership map and whole checksum were checked.
