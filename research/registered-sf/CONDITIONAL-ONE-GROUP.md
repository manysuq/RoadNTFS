# A one-group writer needs completion evidence, not a second checksum

Continuation of [the exact one-fence obstruction](S-PERSISTENCE-ANALYSIS.md).
This is a design study, **not an implementation, benchmark, fault
experiment or recovery qualification**. The baseline remains the #63
ordinary registered synthetic QEMU profile: 512-byte logical sectors,
4-KiB physical groups/folios, fixed native enrollment, serial
64 x 16 KiB pwrite/fsync, native clean readback. The existing RTL5
format, two ordered S fences, exact live audits and F refusal rules
are untouched.

Three distinct conditional paths below avoid a single huge atomic
DATA+D write. The first is particularly attractive because it keeps
the raw native data pages and exchanges ownership just as S does.
None may assume that a logical-sector size or an I/O completion
actually proves atomic persistence.

## The comparison is not between identical recovery contracts

The actual [stock worker](stock_guest.c) does a buffered overwrite,
checks the returned count and live SI, waits for fsync after each
16 KiB call, then closes and unmounts. [#63 results](S-LAYOUT-RESULTS.md)
also independently reopen and compare the complete native streams.
For adaptive all-S revisit, the ordinary cold write/flush counters
are 1600 KiB / 137 vs ntfs3 1536 KiB / 65. Warm through-close times
are 390.38/438.98 ms vs 237.98/250.52 ms for sparse/dense fixtures.
There are 128 Road DATA/D boundaries, not 128 extra DATA copies.

The upstream stable source matching the reported 7.3.8 kernel release
is useful here (the actual distro module is not re-disassembled):
[ntfs3 file.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/file.c#L1438)
uses ordinary buffered iomap writes, then waits for the file range,
writes inode and parent metadata, updates dirty state and MFT mirror,
syncs the block device and requests a final flush. Its
[writeback range](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/inode.c#L1102)
maps to normal native data coordinates and adds the range to iomap
writeback, not a separately published exact old/new S decision.
[Kernel NTFS3 documentation](https://docs.kernel.org/filesystems/ntfs3.html)
distinguishes existing journal replay from full JBD-backed journaling,
which remains a TODO. As a source observation only, the upstream
7.3.8 function does not propagate the final flush call's return code
into its return value; no error behavior of the measured Arch binary
has been tested.

This ordinary comparison is useful but establishes neither a successful
fsync under device failure nor transaction-atomic persistence of an
interrupted 16 KiB stock overwrite. Even four individually atomic native
4 KiB writes can leave two new and two old pages before a fence, with
no saved old bytes to roll back. Metadata consistency and per-fsync
durability after a successful storage fence are distinct from exact
old-or-new application DATA on interruption. Implementing in-place
DATA+SI with one flush could target a stock-like *weaker* contract;
substituting it for Road S/redo and calling that equal-strength parity
would be misleading. This study does not implement such a mode.

## Explicit conditional device model U

The two main constructions require a different, positively established
device interface:

* An explicitly documented and invoked atomic write for each admitted
  protection unit u, including interruption before completion, leaves
  that unit exactly as its old byte string or exactly as the one
  submitted new byte string. Distinct units may persist in any order.
  Ordinary queue alignment, 512e/4Kn geometry, successful clean tests
  and merely using a large BIO do not establish this property.
* All writes have their actual capabilities checked, use the specified
  atomic operation, obey device unit/boundary/max-segment/alignment
  limits and are not split below the guaranteed unit. Home metadata
  groups must be independently safe as well. If a legal atomic write
  cannot be constructed, refuse this profile; do not silently fall
  back to untagged writes under the same wire contract.
* An ordinary successful fence after completion makes all those writes
  stable. An error/indeterminate completion stops publication, prevents
  slot/tag reuse and requires recovery/re-admission. No claim for a
  backend that falsely acknowledges persistence.
* No independent corruption, lost previously stable writes, unsolicited
  raw writes, misdirection, forged sector tags, or read errors masquerading
  as successful old/new reads. Any such detected problem is fail-closed.
  In particular a torn candidate may be skipped only in this restricted
  interruption model; a later independently damaged ACK cannot generally
  be distinguished from an interrupted candidate. Thus new candidate
  classification is a different explicit contract, not the current
  ss_select refusal rule. Do not equate this with generic corruption
  tolerance, or pretend normal QEMU proves U.
* Native clean compatibility only after complete replay/checkpoint,
  exact enrollment, owner/bitmap/bystander checks and clean guards.
  No native driver may change an OPEN Road volume, and raw export of
  an unclean conditional journal is not a native-clean image.

Relevant kernel interfaces: [atomic writes](https://docs.kernel.org/filesystems/ext4/atomic_writes.html),
[queue ABI](https://docs.kernel.org/admin-guide/abi-stable.html) and
[cache/order control](https://docs.kernel.org/block/writeback_cache_control.html).
In particular, verify a nonzero applicable atomic unit and the actual
operation end to end; a generic virtio-blk flush/topology interface gives
no such proof. The current baseline does not have a verified U capability.

## 1. Witness-S: exact one-group ownership exchange (small atomic units)

This extends the differing-bit certificate observation from the prior
analysis into a concrete format/selector. It is not a hash, and it does
not need an atomic 16–32 KiB transaction. It retains a small atomic
unit (e.g. 512 B or 4 KiB) and independently atomically written decision
fragments. Thus a much less capable genuine atomic backend could
suffice, *if U is verified*.

### Body completeness lemma

Choose the future S layout using the existing complete origin and exact
FILE capacity proof. Its raw native DATA destination is disjoint from
the entire previously selected target. Freeze coherent input folios,
read and pin **all old destination units**, with no outstanding writer
or unstable older attempt to those units. Let the old and intended
new byte strings of each unit be O_i and P_i.

If O_i == P_i, store EQ; otherwise choose a deterministic differing
bit j_i and store (j_i, P_i[j_i]). In model U the persistent unit is
exactly O_i or P_i. In the unequal case its observed bit equals the
stored value iff it is P_i. In the equal case either value is P_i.
Consequently all entries matching is an **exact** proof of complete
NEW for arbitrary user bytes, not a probabilistic digest, even when
only disconnected subsets of units persisted. It does not license
asserting exactness for bitwise mixtures *within* a unit.

For 512 B, 12 bits identify a position and one bit records its value;
a canonical EQ sentinel fits in 16 bits. 16 KiB has 32 entries = 64 B;
8 MiB has 16384 entries = 32 KiB. For 4 KiB, use 16-bit position/value
plus a separate EQ bitmap (or a canonical 3-byte entry); 4 units for
16 KiB, 2048 for 8 MiB. The record's exact window/physical mapping
and unit order must be derived from the validated prior/next relation,
never a caller-supplied disk offset. Every sector of an exchanged
physical page, including its nonvisible EOF suffix, is covered.

### New wire and selection, not a reinterpretation of RTL5

A 4 KiB D page is not necessarily atomic on a 512 B atomic backend.
Make each atomic fragment self-contained with full volume/format
binding, monotone attempt identity (session, generation), replica and
fragment ordinal, exact fragment count/wire length, canonical padding.
The body carries exact prior/next/base layout, rank, predecessor
identity, logical coordinate/length, native SI, EQ/bit certificate and
the existing content integrity checks. No fragment can be validly
borrowed from another attempt. Reconstruct only a complete canonical
replica; if two complete replicas claim the same attempt they must
be identical in body. A CRC on the wire remains useful for detecting
ordinary errors, but the completeness argument is the exact atomic
unit+attempt identity, not its CRC.

For example, eight 512-B atomic fragments per 4 KiB replica with a
96-B header each provide 3328 B body capacity, enough for the current
~1680 B fields and 64 B witness. Larger S windows require expanded
bounded banks or explicitly refuse this conditional mode. No unsafe
splits of a guaranteed atomic unit. Replicating the manifest twice as
before is useful, but never combine partial copies into a fabricated
complete one.

Use at least three D banks, so writing candidate g+1 cannot destroy
D_g or its required predecessor D_(g-1). The old alternating two-bank
selector is insufficient if an incomplete new candidate is now a
legitimate state. Persist an exact new attempt/session identity
before new work after every recovery; never reuse an identity after
an incomplete candidate (ABA: old partial fragments from the same
generation could otherwise alias a new attempt). Start a new mount
session only after resolving and fencing recovery/C, no outstanding
writes, and stable OPEN/dirty guards. Disable further writes following
uncertain completion. The new fmt must fail closed in old decoders.

Publication: issue all new raw destination units and independently
atomic D fragments; wait all success; one fence; only then ACK and
publish the parser. Neither selected old data nor the previous
required manifests are touched by this group. On recovery under U,
choose the latest fully reconstructed D whose complete certificate
matches, exact relation/chain/C/H checks pass and bystander/bitmap
checks are satisfied. If the single candidate after the last
accepted prefix is incomplete, the previous target is intact by the
S ownership rule. A fully durable candidate may be accepted even if
its caller never received ACK. Any complete newer record after a
missing required predecessor, inconsistent replicas, impossible
identity or failed read is not silently discarded.

This retains native S exchange, exact old target bytes now mapped
into reserve on successful ordinary operations, actual native FILE
capacity and logical EOF discipline. Native HOME/C still follow
stable selected D. It does not add a promise to restore original
scratch bytes from a failed, unpublished exchange (the scratch may
have been written before D even in today's S). No bypass of exact
native allocation proof.

### Cost/risk

In the small S case the two 4 KiB D replicas and 16 KiB DATA stay
24 KiB/device logical writes per transaction. Additional bank space
does not itself add writes per commit. If all other overhead were
unchanged, 64 commits would require 64 groups +9 session/checkpoint
flushes =73 instead of 137, with the same 1600 KiB logical writes.
This is structural arithmetic, **not** a QEMU result or a latency
prediction. Need an additional exact read of old destination data
per exchange (potentially 16 KiB/tx) and up to many explicit small
atomic I/O requests. Those costs could erase some latency benefit.
Can only optimize after the actual atomic interface, admission and
coherent buffer ownership have been verified. This is the strongest
near-byte candidate in a verified small-atomic-unit interruption
model; no code on today's unverified generic backend.

## 2. PI-colour S: prove the unit's origin out of band

A more specialized variation avoids storing data-dependent witnesses.
Some devices expose application tags independent of the normal data
payload through the block integrity interface. Linux
[Data Integrity](https://docs.kernel.org/block/data-integrity.html)
describes the separate integrity payload and 16-bit application tag,
and the [ABI](https://docs.kernel.org/admin-guide/abi-stable.html)
describes protection interval and tag size. The documentation of
integrity metadata is **not** a guarantee that a DATA+tag tuple is
atomically durable. That additional guarantee, readable/writable
application tags under filesystem control, must be established
explicitly end-to-end before contemplating this variant.

Require U for the entire (data unit, tag) tuple, plus atomic D fragments
as above. Read all stable tags of the disjoint chosen reserve window.
Choose a permitted colour c not present at any destination unit.
With 2 byte tags and 8 MiB /512 B =16384 units, there are far more
possible 16-bit colours than existing tags, even if a small number
are reserved. More generally, explicitly check available colours
> distinct present tags; refuse if not. Store c and the unique
attempt identity in D and write all native DATA units with tag c.
Even if OLD bytes equal NEW bytes, the tag must change.

Every persisted tuple is old or new. No old tag equals c; hence
every observed c is a precise witness that the paired intended new
unit persisted. D with all matching destination tags therefore
selects exact NEW. No assumption of hash collision resistance or
global nonwrapping 16-bit tag needed. A fresh colour is chosen from
the actual old tags on every attempt, and D's full session/generation
identity never repeats. Retain the prior D banks, exact owner
bijection, atomic fragment framing, checkpoint and guard rules from
Witness-S. Do not classify missing tags as incomplete if the actual
fault model includes independent damage to an already acknowledged
record; report failure rather than pretend that ambiguity is solved.

The additional storage is out-of-band: eight bytes of protection
information for every 512 B of DATA would be 256 B for a 16 KiB
window (16 KiB for 64 requests). D itself and other metadata may
also need PI overhead. Logical writes remain close to the current
1600 KiB; physical-media traffic is device-specific, not visible
from logical sectors alone. Need a tag-read path (potentially reads
the whole unit), explicit protection payload with correct guard/
reference tags, no tag replacement by auto-integrity generation,
no loss under layering/merging, no concurrent writers or discard.
At clean native export the normal raw DATA bytes remain exactly as
S, but native/stock PI handling must be verified; an unclean raw
image with stripped tags is *not* recoverable by this format.
This is an opportunity for hardware with true atomic data+metadata
tuples, not a justification to enable an ordinary QEMU option or
read a real disk. No applicable capability is currently established.

## 3. Tagged redo ring: one durable group without native exchange

A complementary design for the F fallback avoids carrying OLD
payload at all. It uses U for fixed log cells (one 4 KiB atom each,
or safely reframed smaller atoms). It does not assume a single
atomic write spanning the entire transaction and does not rely on
known-zero banks or the monotone-bit encoding of the earlier
study. Different ordinary native placement: fixed target layout,
no ownership exchange. Native reserve remains untouched in this
route. It thus is a new F-like mode, not the exact ordinary S
postimage/rank.

### Exact cell record and acknowledgement

Write a canonical self-contained redo stream with NEW bytes,
logical bounds/tail, exact file identity, timestamp/metadata
witness, transaction predecessor and checkpoint identity. Every
atom has a header binding volume, session, generation, slot,
fragment ordinal/count and length. All expected atoms with
matching unique identity are necessary for completion; a fragment
is exactly old or new under U, and identities never repeat, so
a complete record contains **exact intended NEW bytes**. This is
why an independently checksummed untagged payload is insufficient.
Use the same fresh-session and error quarantine rules as Witness-S.
A fixed 16 KiB window plus <=256 B of compact redo body metadata,
with e.g. 96 B header in each 4096 B atomic cell, fits five cells
(5 x 4000 B room, 20 KiB/device bytes), provided the actual
canonical body fits. No reliance on compression. Larger requests
need explicit larger capacity/admission; generation/slot wrap
must refuse before ambiguity.

No native HOME for L_g before all of L_g became durable. Thus no
OLD image is needed to roll back an incomplete L_g: its target was
not overwritten by that transaction. The authoritative latest
value is the last complete log for a page, or already verified
native HOME; cold reads and partial-page updates must consult
an ordered overlay until the newest HOME is complete. Dirty
in-memory reads cannot bypass the overlay, and overlap/coalescing
may not publish an unwritten logical value. Fixed native allocation,
exact full FILE reconstruction and bystander safety still apply.

### A checked pipeline, not a deferred second fence per ACK

Let F_g be the successful publication fence of generation g.
Use three logical slots for the simple per-generation checkpoint
example. The only fresh client transaction in F_g is L_g; earlier
HOME/C writes are already authorized by earlier successful fences.

| group | writes before its fence | stable C afterwards | live log afterwards |
|---|---|---|---|
| F1 | L1 in slot1 | C0 | L1 |
| F2 | L2 in slot2 + HOME1 | C0 | L1,L2 |
| F3 | L3 in slot3 + HOME2 + C1 | C1 | L2,L3 |
| F4 | L4 in slot1 + HOME3 + C2 | C2 | L3,L4 |
| F5 | L5 in slot2 + HOME4 + C3 | C3 | L4,L5 |

Induction: before F_g (g>=3), C is g-3 and HOME through g-2 is
stable; logs L_(g-2), L_(g-1) remain fully durable. Slot for L_g
is outside that live suffix. C_(g-2) is allowed because its HOME
was stable at F_(g-1). HOME_(g-1) is allowed because its log was
stable at F_(g-1). Writing C_(g-2) and HOME_(g-1) with L_g can
persist in arbitrary order: neither C nor HOME is depending on an
unflushed write in this group. A successful F_g stabilizes all
three, permits ACK(g) and releases L_(g-2) only **after** the
fence. If L_g is incomplete, no later g+1 or HOME_g has been
issued in this serialized protocol; whichever allowed C state
persisted, the earlier durable log suffix needed from that C
was not reused. If L_g is complete, replaying the complete
consecutive suffix from C reconstructs the exact target in order.
An earlier HOME can have partially advanced, but its log remains
available; replay idempotently overwrites complete native ranges
in generation order. Missing interior complete records, invalid
control identities or read errors fail closed. Native dirty guards
remain dirty until full replay/HOME and C/H CLOSED are stable.

Each checkpoint C/H record needs atomic canonical fragments,
retention and the same exact selection/identity proof; no arbitrary
1 KiB FILE atomicity. Use safe full native 4 KiB group writes
with preserved bystanders and exact reconstructed SI. A group
already advanced beyond C can be checked against the exact
permitted sequence of partial native HOME images within the
retained log suffix, not accepted from CRC alone. No independent
native access during replay. Recovery must establish a new
durable session identity before writing any slot.

### Bounded checkpoint epochs

Per-generation C and FILE updates would waste bytes. Instead choose
checkpoint intervals K, carry full logical update order in the
retained suffix, coalesce SI/native metadata to the boundary and
only release log slots after C for that boundary is durable.
For boundary G, F_(G+1) contains HOME_G plus exact FILE metadata
through G; once successful, F_(G+2) may include C_G. K=32 therefore
needs at least K+2=34 slots for the worst ordinary stage before
C_G stabilizes (L1..L34 when G=32). It is not sufficient to have
only two “alternating” banks. At clean end, fence last outstanding
HOME+FILE, then C, then H CLOSED and clean guard using ordered
existing semantics; no unflushed close claimed complete.
Checkpoint+next publication coalescing depends on the earlier
stable HOME invariant; no fsync is delayed awaiting another
client transaction.

For 64 independent 16 KiB updates: 1280 KiB log (20 x 64) +
1024 KiB native DATA (16 x 64) =2304 KiB, plus session/FILE/C
overhead, say 2368 KiB if the same 64 KiB fixed overhead holds.
A K=32 ring alone requires 680 KiB; current control file has
only 38 pages =152 KiB. Replicating full records would cost more.
No benefit for the pressure trace from pretending to eliminate
the native DATA, since these updates are at fixed native
coordinates. Coalescing overlapping already durable records can
reduce HOME count only if the retained log/overlay still gives
exact per-ACK state and C is not advanced beyond its proof.
Hypothetically 64 publication groups + about seven other mount/
session/final-close fences =~71; actual group counts depend
on the final wire and checkpoint scheme. No measured latency.

This path is a potential one-group F fallback with less payload
than a full OLD+NEW fixed WAL, but probably higher write traffic
than current all-S. Mixing it with Witness-S in one session would
require a unified replay/overlay proof: an S ownership exchange
must not publish a view over a pending fixed HOME which will
subsequently write a now-retired physical extent. Until that is
proved, require a separate profile or durable quiescent transition;
do not estimate hybrid speed using independent per-route counts.

## Can the generic writer get the same benefit by moving the work?

* Preparing a deterministic next S allocation, candidate or
  old-copy/intent record in the preceding fsync cannot authenticate
  the unknown future payload. The next serial client has not yet
  provided its bytes. Making that intent selectable before DATA is
  stable simply recreates the #64 ambiguity.
* Starting DATA writeback in pwrite and using the first fence
  asynchronously can hide some wait when there is computation
  between pwrite and fsync. In the immediate serial stock worker
  there is no independent next transaction to overlap, and
  moving that fence into pwrite changes neither required stable
  ordering nor through-close work. Concurrent group commit is
  still worthwhile in a genuinely independent multi-writer
  workload, but not a serial fsync proof.
* Real durable metadata on a distinct persistent-memory domain
  could replace D's costly disk flush by a faster second durable
  event, conditional on coherent volume pairing and documented
  atomic metadata persistence. Native FUA can similarly package
  the second event differently. Neither eliminates the two stable
  events generically, nor does the current baseline establish
  those capabilities.
* Cold admission and repeated live native proof remain a separate
  cost. A mount-lease/write-set isolation design could in principle
  maintain an immutable census inductively: start with full census,
  gate every DATA/control/FILE/guard write to an exact allowlist,
  validate every changed protected group, and invalidate on any
  untracked mutation or coherency loss. This would require complete
  exclusive write mediation through block/cache paths and a precise
  fault/trust contract. Current [census](CENSUS.md) instead compares
  **all** current coherent record/bitmap bytes on every admission;
  dropping the live input check (or trusting a cached hash) without
  that proof weakens the current check. Same for lazily verifying
  an unchecked selected target CRC vector at mount. Neither is
  a justified generic serial durability optimization today.

## Decision and next gate

| mode | stable groups per serial transaction | rough DATA/record bytes per 16 KiB | unverified requirement |
|---|---:|---:|---|
| current S | 2 | 24 KiB | none newly assumed; ordinary scope only |
| stock ntfs3 ordinary overwrite | 1 | native DATA+metadata | not the exact old-or-new Road contract |
| Witness-S | 1 | 24 KiB + old-destination reads | exact small atomic-unit persistence, new selector |
| PI-colour S | 1 | 24 KiB + PI and tag reads | atomic DATA/tag tuple, tag control, new selector |
| tagged redo ring | 1 | 36 KiB before checkpoint overhead | atomic log cells and complete replay/overlay proof |

Witness-S is the first conditional candidate worth revisiting *if*
a backend with an explicitly supported atomic unit is available.
It would preserve native ownership exchange and near-stock logical
bytes, unlike full-log duplication or huge atomic cells. The PI
variation and redo pipeline are alternatives, not fallback guesses.
Before any opt-in implementation: verify actual atomic operations
including the device+transport+backing layer, define the scoped
interruption vs damage/refusal contract, prove exact control record
framing and recovery/reuse, and require explicit admission. Then
ordinary matched synthetic QEMU and native readback only can
measure the performance and clean compatibility of the new mode,
not validate interrupted operation. The present generic virtio
profile cannot honestly establish those prerequisites. No kernel
changes or new timings are proposed for it. No near-stock speed
claim is made for any unimplemented design.
