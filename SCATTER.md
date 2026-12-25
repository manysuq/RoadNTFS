# Raw buffered scatter variant

The earlier marker-free raw window implementation remains in branch
`bufferedperf` (code 732fb97, evidence 0e802ab). This optional raw-only
optimization uses up to 32 arbitrary distinct logical complete blocks in
one active inode; strict deferred undo-journal mode remains a contiguous
window because its journal header describes that logical range.

Slot fields: logical aligned address, independently verified physical
address, exact minimum/maximum requested byte interval inside the block.
Requests are individually Rust-validated before stage. Stage checks
existing physical identity, distinct slots, capacity and new partial
read success before mutating previously accepted active slots. New slots
can be filled directly in unused tail buffer bytes; no quadratic copying
of prior prefix/union. Full slots overwritten by input don't read old
data. Raw mount needs one 128 KiB buffer instead of two plus header.

Drain validates original covered byte interval and exact physical mapping
individually for every slot with the same Rust `plan_overwrite` function;
a sparse hole between separately allocated slots is not placed in the
plan. Sort/coalesce logical cache invalidation ranges, then submit/wait one
existing checked discontiguous physical block batch. No hardware flush at
read/capacity/other-inode drain; hardware durability on fsync/syncfs/umount
or O_SYNC/DSYNC only, error latch unchanged. No undo or data atomicity
promise in raw mode. All guarantees and limitations in BUFFERED.md still
apply. Strict journal data and metadata formats unchanged.
