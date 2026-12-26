# Actual kernel M4: whole-record checkpoint coalesce and durable ACK fence

Independent opt-in modifiers for actual async redo only:
experimental_redo_coalesce_checkpoint and experimental_redo_commit_fence.
No changed persistent record layout, payload→flush→marker→flush or
home→flush→tail→flush ordering; unchanged clean handoff/recovery, no
native $LogFile claim. Default M3 async and old sync/undo remain.
Same active SB mode mismatch refused, no live modifier change.

Coalesce validates all cached CRCs before home writes, then may skip
an older committed record only when EVERY one of its complete physical
postimage targets is present in some later record of the same retiring
prefix. Partially shadowed records remain fully ordered. All durable log
records retained until final home flush and durable tail; interrupted
checkpoint replays full prefix via unchanged recovery. In-memory
skipped count published after durable retirement only.

ACK fence: each ordinary successful strict async write already flushed
payload and marker; no volatile ordinary writes outside WAL. fsync/syncfs
under same mount writer lock return success for already durable committed
WAL (or later durable home/tail) with error latch check, without redundant
explicit driver flush. Native clean handoff still requires full home
drain on unmount. If a later checkpoint fails, acknowledgment remains
durable in log, later fsync/syncfs/read/write report failure. This does
not remove either commit barrier or permit stage-in-memory ACK.

Verified actual kernel: 4/4 new redo models incl full coalesce cut
sweep, full current suite; actual QEMU M4 suite REDO_M4_SUITE=PASS.
Two actual overlapping edits PWRITE→FSYNC→SYNCFS then abrupt cut:
raw OLD home, durable marker seq2/3 old tail1, exact new replay and
native clean read. Actual worker home WRITE EIO after ACK with both
flags: fsync/syncfs failure and read/write latch; exact new recovered
raw and native. Forty actual commits (24 partial, 16 full 128KiB
repeated), kernel kmsg **26 wholly superseded records skipped** after
durable home/tail, exact entire raw image and native clean reopen,
retired41, same-SB mismatched modifiers refused.
Logs/fixtures tmp/redo-m4-suite-dvgxnar9, tmp/redo-m4-suite.log;
exact binary tmp/binaries/redo-m4-verified.ko. No host install/mount.

Next actual measured matrix against M3 async and native under identical
128KiB O_DSYNC+pwrite+fsync+syncfs, FIRST/WARM and 16 repeated writes
+ final durable unmount. Coalesce alone vs combined isolates actual
fence effect at same coalesce semantics. Record actual skipped counts.
