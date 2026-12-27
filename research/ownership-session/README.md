# Session-guarded range ownership (S → S only)

Experimental new **incompatible on-volume format** for a fresh lab image.
Do not place it on an existing branch's control file. This is a generated,
bounded kernel module with ordinary VFS pwrite and fsync, not a production
NTFS driver. No conversion/format guessing of existing selectors.

Two 4KiB replicated, alternating header banks record OPEN/CLOSED serial,
native layout epoch, exact baseline mask, and the last selected manifest's
canonical checksum. Two further alternating banks record the entire current
and predecessor ownership masks, writer session serial, epoch and changed
DATA checksum. A mount validates actual owners, native FILE records, volume
guards and selected range data, not just CRCs. It checks canonical byte
encoding, pair equality for the same generation, adjacent generation masks
and header transitions. The nonselected twin is reserved complementary storage,
not an old snapshot. Out-of-format or otherwise invalid nonempty replicas
are refused conservatively; no availability claim for an unreadable copy.

The first accepted fsync opens the session and sets native dirty flags once.
Before a new logical ownership change, wait for the **previous native HOME
checkpoint to be fenced**, prepare/verify the future parser and group images,
then write just dirty DATA + fence and the next replicated decision + fence.
The new logical parser can serve reads immediately; a delayed worker installs
expected native groups with one more fence. At final unmount, drain and
publish CLOSED before clearing native dirty flags. A clean no-edit remount
must issue no writes. This S-specific protocol is not a law for F or a
complete native NTFS log. Volume exclusivity remains necessary.

Reproduce with the pinned kernel/QEMU setup used by the parent fixture:

    python3 research/ownership-session/session_model.py
    python3 research/ownership-session/test_wire.py
    python3 research/ownership-session/session_gate.py shared
    python3 research/ownership-session/session_cycles.py
    python3 research/ownership-session/session_gate.py bench

Strictly separate evidence: ordered model/positive C wire checks are not a
storage-failure simulator; a clean boot and stock ntfs3 open are not power
loss qualification. [The next design](SUPERSEDE.md) describes how actual
native HOME work could be coalesced; the kernel code here still drains before
each next S epoch. Kernel comparison results must include final close/drain.
