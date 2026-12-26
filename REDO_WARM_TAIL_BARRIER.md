# Warm selected-tail stabilization before slot reuse

Previous recovery barrier stabilized verified pending log only when count>0.
A failed final retirement flush can leave a CRC-valid newer tail in live device
cache although older tail remains durable. HOME is already durable: warm open
may see count0 and reuse a logically retired slot. If first new descriptor
reaches storage before the volatile tail, another crash selects older tail and
finds its still-committed descriptor overwritten, causing fail-closed EUCLEAN.
This violates recovery availability for prior acknowledged writes even though
HOME is already exact. It is not a new loss of acknowledged data itself.

Every non-init attach, after exact setup/owner mapping/full log verification,
now flushes the selected tail and verified pending log before any replay write
or writable state exposure, even if count0. Failed flush refuses mount without
home/tail mutation. Explicit zero initialization already writes+flushes both
separate tail copies and skips the redundant recovery flush. Ordinary append,
ACK, fences and checkpoint ordering unchanged. No altered on-disk format.

Core commit `3c692e3269b517d0e066c6230284cb9cc0964ba2`, originally isolated
from verified multibio 6d29ce9. Normal module SHA256
`2b3b1a699beb8ad50969fbe6a114367997a9207888d7f14f86595d46a70a8b3c`.
Kbuild no warnings, 150/150 pure tests +2 historical ignored.
`tmp/tailguard-model.log`: v2+v3 old helper counterexample warm tail, durable
first reused descriptor, subsequent actual power loss -> EUCLEAN; fixed guard
36 cuts (guard and every reused-slot append phase), exact prior HOME and
old/new later unacknowledged record recovery. Earlier warm marker tests now
assert empty non-init performs one flush.

Actual private regular QEMU guest `tmp/redo-tail-guard-suite-ux9wsxmo`,
`tmp/tailguard-suite.log`: one original async pwrite+both fences ACK; exact
payload write→FF0, sole certificate write→FF0, HOME write→FF0, inactive tail
write→FF−5; worker failure latches fsync/syncfs. Same-device warm remount without
reboot sees empty selected tail, trace FF0 and NO positive writes; 8 subsequent
original ACKs wrap/reuse sequence9, exact independent native read-only and raw
image/owner/allocation proof. QEMU may persist cache-visible tail despite EIO;
actual trace proves barrier, ordinary volatile-tail recut is established by
pure model. Cold initialized-empty attach FF−5 with no positive writes, complete
64MiB image equal byte-for-byte, later exact native. Identical keepalive sentinel
write before mount solely inside fixed audited PID1 synthetic guest avoids
QEMU clean-generation flush coalescing; no host/raw user disk access.

Earlier full marker recovery actual regression `tmp/redo-replay-guard-fuvapp9p`
PASS: same-device warm marker flush error with verified pre-replay barrier,
selected home error then native replay, first recovery flush EIO no mutation.
