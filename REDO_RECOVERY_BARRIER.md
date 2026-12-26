# Verified pending log: warm-remount replay durability barrier

Base A1 eeb1b7d. Ordinary crash-recovery reliability, no changes to
steady append, ACK protocol, log format, native mapping proof or normal
checkpoint scheduling. Both v2 and v3 actual attach now call recover_all
after the complete pending log, checksum and independent native
owner/mapping/bitmap proof. If pending records exist, issue a durability
flush BEFORE ANY home replay writes; failure refuses mount without
touching data or tail. Empty attach no extra flush. The stable-log-only
checkpoint_all helper remains unchanged for existing callers/proofs.

Reason: an error returning from marker flush does not prove complete
marker either persisted or absent. On **warm** remount without reboot,
device read may return valid marker from live volatile cache. Treating
read-visible as durable before home replay was not justified. A subsequent
power cut during replay could lose the marker and leave partly homed
unacknowledged operation, violating old/new. Cold restart generally reads
persisted media; all historical cold tests remain valid but did not
exercise same live-cache remount. No claim about physical-media faults
beyond the previously defined honest persistence contract.

Pure Sim test exactly reproduces old stable-log-only helper contract
counterexample after final marker flush EIO: warm open sees complete
record, first home WRITE persists with error, crash loses volatile marker
and has mixed home. New recovery-only barrier tested for v2 singleton
and v3 two-member, all 36 ordinary recovery I/O cut outcomes. Failed
first flush leaves all home untouched; complete marker stable before
any later home cut; subsequent recovery exact. Empty attach no I/O.
Full actual source model/parser regression 140 passed, 2 historical
ignored, warning-free kernel7.3.8 Kbuild/MODPOST/BTF.

Actual normal module candidate SHA256
a5f9bdf0f43eb483ce626ea7132fb37c69b79b0411d840610f5d27c5fb613fd3,
retained tmp/binaries/recovery-guard-verified-candidate.ko.
Only private QEMU regular-file clones through existing narrow archive
whitelist, no host devices/mount/module installation/sudo.

Actual guest gates:
1. Same QEMU device, two original v3 callers return EIO at ambiguous
   marker publication, proven actual group attempt failed. Close/unmount
   latched failure, NO reboot; mount same block device again. Captured
   guest block_rq trace first FF completes0, then positive WRITE issues
   for home, exact complete new content and stock native RO after clean.
2. Same warm remount sequence with ordinary selected first target
   physical sector WRITE EIO in recovery. Trace first FF success before
   any home WRITE. Abrupt cut, valid group, old tail and each raw target
   exactly old or new, unrelated bytes unchanged; one sample seven
   changed blocks (actual arrival order may change count). Subsequent
   actual recovery exact native new. Both warm gates passed twice,
   tmp/redo-replay-guard-_y7lmkdg and tmp/redo-replay-guard-m_mw6uih.
3. Actual first recovery FLUSH EIO before any positive WRITE. Initial
   attempts on clean backend (flush_to_disk and flush_to_os) coalesced
   first guest FF to success and injected error on the later home flush;
   **not** preflush coverage, preserved logs, rejected by independent
   trace/raw checks despite mount returning EIO. Corrected fixture in
   separate private guest: prior to mount, exact 64MiB fixture geometry
   and known /occupied.bin one 4KiB block LCN8768 verified (all 'O' bytes)
   then identical O_DIRECT read/write of that dedicated synthetic data
   block, no logical byte changes. This creates a real backend write
   generation so first recovery disk flush is not coalesced. Trace
   first FF completion −5, NO positive WRITE issue in recovery; mount
   refused. Abrupt VM cut raw entire 64MiB image byte-for-byte identical
   to pending source, including sentinel and anchor. Subsequent fresh
   actual native recovery exact new. Final root
   tmp/redo-replay-guard-52w81dj3, log
   tmp/redo-replay-guard-cold-evidence.log, REPLAY_GUARD_COLD=PASS.
   This is actual backend injection, not a bypass/test-only driver.

Exact source seed and prior A1 options/cut fixture hashes unchanged
through tests. Reproduce complete suite with
RNTFS_CPUSET=8-9 python3 scripts/redo-replay-guard-test.py;
--cold-only runs just deterministic recovery-flush-fail + recovery.
QEMU injection reference https://www.qemu.org/docs/master/devel/testing/blkdebug.html .
Source test tmp/warm-recovery-model.log and full regression
tmp/warm-recovery-model-full.log, build tmp/warm-recovery-kbuild.log.
A1b peer should cherry-pick this discrete recovery guard before future
combined tests. Normal clean-mount performance unchanged (no pending
records; no extra flush). No native Windows or physical power-cut claim.
