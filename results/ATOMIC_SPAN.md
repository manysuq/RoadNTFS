# M1c — atomic multi-block ordinary partial span

User-space synthetic worker supports commit_span(owner, owner_sequence,
ordered checked home plan, first-block byte offset, bytes), exactly one
complete-postimage transaction. Plan count must equal round-up of span,
unique in-bounds homes, ≤layout max 32 blocks. Arbitrary fragmented order
accepted. All addresses are synthetic; future integration must
independently prove actual NTFS mapping/ownership under mount/inode
locks, not replace existing checks by this API. No allocation/growth,
metadata treatment, silent splitting or stronger native claims.

Atomic edge RMW under same admission/write mutex; fully overwritten
blocks don't read old images. Partial edge read error occurs before
transaction writes; caller reports failure, already accepted records
unchanged. All plan targets validated before any edge read. Preserves
other bytes/slack and other home blocks. One-block commit_patch remains
a guarded convenience wrapper.

Local 17/17 release tests, clippy clean: fragmented 3-block write with
simulated full-middle read failure (must not read); complete invalid
plan and partial edge EIO control (no persistent I/O); max actual 32-block
span with both edge-slack bytes; actual concurrent crossing spans with
disjoint overlapping-block bytes. Original undo-independent redo crash
sweep, worker failure/concurrency and full wrap unchanged.
External peer 4/4 independent span tests: 80-block full oracle, overlaps
ordered by actual sequences, max 32 + last slack, duplicate/out-of-range/
wrong-length/33-block refusal without any I/O, edge read failure leaves
old, full overwrite no read. See sibling roadntfs-redo-review/span.rs.
No actual VFS integration tested.
