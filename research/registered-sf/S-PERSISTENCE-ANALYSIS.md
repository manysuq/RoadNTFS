# S publication: what would actually remove a durability boundary?

## Result and scope

No new generic production or experimental protocol is justified by this
analysis. This note considers replacing the two ordered persistence
boundaries of the registered S path **without weakening** its intended
durable-acknowledgement, exact ownership, deterministic selected-state and
native-clean-interoperability requirements. It does not claim that the
existing path has been qualified for every power-loss state. Its exercised
scope remains ordinary enrolled synthetic QEMU operations and native clean
readback; malformed records and some incomplete states fail closed, and
unclosed F explicitly refuses recovery. There are no new disk writes,
fault/cut runs, recovery runs, kernel changes or timing measurements in
this note. The accompanying Python witness uses only byte strings.

Baseline: [#63 results](S-LAYOUT-RESULTS.md), all-S revisit, both record
densities, 64 serial 16-KiB pwrite/fsync transactions with clean close:

| Road adaptive | ntfs3 |
|---|---|
| 64 S / 0 F; 1600 KiB / 137 flushes | 1536 KiB / 65 flushes |
| warm 390.38 / 438.98 ms | warm 237.98 / 250.52 ms |

The write-byte penalty is only 4.17%; the warm-time gap is 1.64x / 1.75x.
The cold admission/census cost is a distinct additional gap. These are
the prior ordinary QEMU observations, not physical-device guarantees.
No additional S capacity or packing change can eliminate the *per
transaction* publication boundary in a trace already using S exclusively.

## What must remain invariant

* Before publication, the entire previously selected target remains
  intact. Only the disjoint proven reserve coordinates receive the
  proposed new payload. Their old contents are not necessarily zero,
  nor an immutable retained copy.
* A selected D advances the exact generation/layout, validated relative
  two-owner bijection and native timestamp/replay state. Its selected
  DATA must be the proposed complete payload, not a third value. An
  acknowledged transaction cannot silently revert. An unacknowledged
  transaction may select the old or the complete new state when a
  correct recoverable publication is possible; corruption that cannot
  be resolved must not be silently interpreted as an old generation.
  This is the intended safety contract, not an assertion that all
  existing interrupted states are automatically mountable.
* H (session/dirty guards), C (stable native HOME checkpoint) and D
  (selected ownership) are separate authorities. The stable native
  FILE group is checked against the exact checkpoint/selected images;
  C cannot run ahead of stable HOME. Real allocation and bystander
  census, exact reserve complement, tail bytes, native FILE/USA and
  bitmap checks remain in force. No claim is made that another NTFS
  driver can safely mount an open private transaction; interoperability
  is for the verified clean native result.

Source map: [session_wire.h](kernel/session_wire.h) encodes full 4096-byte
H/D/C replicas, canonical padding, CRC32, alternating parity, exact
predecessor and same-generation checks; [session_state.h](kernel/session_state.h)
opens/closes, selects, verifies, and writes HOME;
[guest_swap_kernel.h](kernel/guest_swap_kernel.h) submits S DATA, fences,
calls ss_decide, and publishes the parser only after durable D;
[super_kernel.h](kernel/super_kernel.h) reads the selected target CRC
vector and advances C after stable HOME. [pool_map.h](kernel/pool_map.h)
validates actual disjoint physical spans. The pin and
[swap_fixture.h](kernel/swap_fixture.h) anchor the enrollment, geometry,
FILE groups/guards and owner coordinates, not arbitrary future contents
of the scratch reserve.

Current serial path:

```text
(old target X + its selected D, stable)
    write complete NEW P to Q reserve; wait data completions
    fence A: P stable
    publish two canonical replicas D(g), both point to Q
    fence B: D(g) stable
    publish in-memory parser; ACK
    ... deferred native FILE group HOME; fence
    ... publish C(g); fence
```

With a volatile write cache, completed I/O alone is not a persistence
guarantee. The rule "D(g) is not issued until P is stable" requires a
dependency between two stable events for each serial accepted S. A
single final flush proves both stable **after** success but cannot
establish an order for any subset which reaches stable media before
success. A subsequent serial client cannot provide its next independent
payload before the current fsync returns. For this protocol and workload
therefore at least two stable publication boundaries per accepted S.
This is a conditional bound on the present protocol and interface, not
a universal bound on all file-system architectures or on the number of
block-layer FLUSH commands on every device.

The 137 flushes account for 128 DATA/D boundaries (2 x 64) and 9
ordinary mount/session/checkpoint/close flushes: mount 1, H OPEN and
dirty guard 2, two HOME/C checkpoints 4, H CLOSED and clean guard 2.
Replacing only the data/D pair with one hypothetical flush would give
73, not automatically 65. The 1600 KiB account is 1024 KiB DATA,
512 KiB D replicas and 64 KiB of H/C/guard/native group writes; one
final fence alone saves no bytes. Neither arithmetic predicts elapsed
time on a different protocol.

## Concrete counterexample to the tempting merged flush

Try leaving the exact format unchanged, writing DATA and D in one
unordered durability group, then selecting D only if all existing
checks match. This does **not** close the persistence proof, even under
an optimistic *512-byte old-or-new sector atomicity* model.

Take a four-page S request. Let Q be 4096 zero bytes, P be the same page
except its first five bytes are hex 41 06 71 db 01; let R be 4096
bytes of 0x42. The present CRC32 equals standard zlib CRC32. Exact
arithmetic ([witness](crc32_selector_witness.py), no disk operations):

| field | Q,R,R,R | P,R,R,R |
|---|---|---|
| first 4KiB CRC32 | c71c0011 | c71c0011 |
| concatenated 16KiB CRC32 | cd333754 | cd333754 |
| four page CRCs, little-endian bytes | 11001cc7581e9923581e9923581e9923 | same |
| CRC32 of that vector | dfddd12c | dfddd12c |

Appending the same remaining selected-page CRCs to this vector (and/or
prepending an identical prefix) leaves the whole target vector
identical. The CRC witness works with the actual payload aggregate and
the aggregate of per-page checksums, not just one of them.

Choose a valid prior S placement with an available four-page reserve
whose bytes are Q,R,R,R and whose old target is T,R,R,R, where T is
4096 bytes of 0xa5. No EOF or allocator ambiguity: choose a fully
visible aligned interior range. Hold the earlier stable state, same
timestamps/epoch, chosen placement, native groups, and all other
bytes fixed. Both new requests cover the same range and thus have
identical D fields and D replicas under the unchanged S format.

* A: requested replacement Q,R,R,R. Both new DATA and D become stable,
  successful fsync returned. Deferred HOME has not yet started.
* B: requested replacement P,R,R,R. D replicas reach stable storage
  during the merged group. The first 512-byte DATA sector does not
  reach stable storage, so its original zero bytes remain. All other
  requested DATA bytes were already present. No successful fsync;
  deferred HOME has not started.

The resulting persistent images are **identical byte for byte**,
including the old target, the reserve, both D replicas, prior D,
H/C/FILE groups/guards, map, selected page CRC vector and D CRCs.
The actual value in Q is the correct committed value for A, but is
neither the old target nor the complete intended new value for B.
The canonical selector accepts that exact D; the selected DATA CRC
and whole-target CRC also match. No recovery function inspecting
only that image can return the exact acknowledged value for A and
an old-or-complete-new result for B. Refusing both would also refuse
the intact acknowledged A with no subsequent media corruption.
This is not a probabilistic argument about typical data.

Under the existing ordering B's valid D cannot be issued before the
successful stable DATA fence. The example establishes a new ambiguity
introduced by the proposed merger; it is not a comprehensive proof of
the existing recovery implementation against all other fault models.

### Scope of a stronger bounded-certificate obstruction

For a fixed 16-KiB destination, assume a torn unconstrained write may
leave a bitwise mixture of old and intended new bytes (without a
documented minimum atomic unit), and the previous reserve payload is
arbitrary and not exactly recoverably retained elsewhere. Hold the
previous selected X and other outside content fixed. Let n = 131072
bits, and for each candidate P other than X consider previous scratch
bytes O(P) = bitwise NOT P. A deterministic protocol may calculate
any certificate from O(P), P and the fixed context, but suppose the
total newly persisted information outside that destination is b < n-1
bits. This includes every metadata byte and any remembered old
scratch summary in those writes. There are more candidate values
than certificates; two distinct candidates P1 and P2 have identical
certificates. An interrupted write from O(P1) to P1 can leave P2
(a bitwise mixture covers all n-bit strings), while its metadata
fully persists. This entire state equals the acknowledged P2 case.
P2 is neither X nor P1, so recovery cannot meet both requirements.

Two 4KiB D pages alone have at most 65536 bits, and identical copies
at most 32768, even before format constraints. Replacing the CRC
with any bounded digest/manifest is not a proof under this tear
model and these storage assumptions. The result is deliberately
limited: it does not cover guaranteed sector atomicity, known
monotone scratch, recoverably retained previous scratch, extra
full-payload storage or data-dependent placement supplying additional
persistent information. It is not a claim that one-fence algorithms
are impossible in general; the explicit CRC counterexample above
needs only one unchanged sector of the *current* protocol.

## Alternative architectures and their proof obligations

### A. Async commit with a data certificate (cheap writes; not enough here)

Submit native payload and manifest together; use a larger digest,
checksummed fragments or readback, and select only a complete
transaction. An asynchronous checksummed journal is a real technique
(e.g. [ext4 journal layout](https://docs.kernel.org/filesystems/ext4/journal.html)
and [journal_async_commit](https://docs.kernel.org/7.0/admin-guide/ext4.html)).
But this proposal is not the same contract. Replacing CRC32 with
SHA256 drastically lowers the likelihood of an accidental collision
but gives no exact proof for arbitrary bytes/tears; I/O readback
from a volatile cache is not proof of persistence. More fundamentally,
a candidate D with bad payload can be an incomplete unacknowledged
write after unordered publication, or an acknowledged write followed
by damage. Unconditionally rolling back such a record can lose a
previous ACK; unconditionally refusing means new incomplete-DATA
states can prevent mounting an otherwise intact previous selection.
The existing decoder refuses noncanonical nonempty replicas; hiding
the problem by declaring their bytes "not committed" changes the
selection/refusal rule.

There is an interesting **conditional exact** sector certificate:
if the device actually guarantees each 512-byte sector after
interruption is exactly old or exactly new, and there is no later
corruption, choose one differing bit for each changed sector of the
old scratch and NEW, record its 12-bit position and expected value
(or an unchanged sentinel). A compact 2-byte entry per sector fits
the 16KiB case (32 entries, 64 bytes). Every changed sector matching
that bit must be exactly NEW in this restricted model. But previous
content must first be coherently read; the D certificate itself spans
eight sectors and needs exact generation-tag framing and stable prior
record retention, and its maximum 2047/2048-page S window needs
approximately 32KiB of such entries, not a single 4KiB D. Need a new
record-ring/reclamation scheme preserving at least the latest and
predecessor while an incomplete candidate is installed; an invalid
candidate cannot be confused with damage to the selected record.
No all-or-old sector contract or post-ACK corruption exclusion
has been established for the current transport/media. A reported
512-byte logical / 4096-byte physical sector or 4096-byte folio
is not that contract. No implementation under an unstated model.

### B. Self-validating full redo record (different storage; heavier writes)

Instead of publishing a compact pointer to not-yet-durable native
DATA, put complete NEW plus exact generation/layout/metadata in
a self-validating private record. Allow the native reserves to be
partially written as long as a complete authoritative record
can reinstall them before HOME. A log record must be distinguishable
from *every* incompletely written candidate allowed under its fault
model. Ordinary checksums have the ambiguity in A.

A concrete theoretical construction under a **known-zero,
monotone old/new-bit** model: encode each eight-bit symbol into
an eleven-bit constant-weight-five codeword (C(11,5)=462 >=256).
A partial subset of written one bits cannot be another complete
weight-five word: matching weight proves all intended ones reached
the precleared bank. Include generation, ownership witness and
all variable fields in the encoding, enforce canonical length and
padding, and make the predecessor distinguishable. Use separate
stable-zero spare banks, preserve current and predecessor, reserve
an additional retiring bank to clear safely in the next commit.
A complete record then gives the full exact NEW even if native DATA
was incomplete; an incomplete record cannot be selected in this
model. Warm reopen still must establish stable-zero/free generation
state before reuse. Native HOME/C/guards must not run ahead of a
durable selected record, and native DATA readback must be repaired
before native commit. This does not distinguish an ACKed record
subsequently damaged from an interrupted candidate, and arbitrary
torn/random values can yield valid alternate codewords. There is
no monotone tear guarantee established for the current device.

The storage costs differ profoundly from S. As an illustrative
uncompressed implementation, 16KiB NEW + 1680 bytes of D fields,
11/8 encoding and 4KiB alignment require 28KiB per full record.
Even a single record written once and retired bank overwritten
with zero once per steady-state transaction, plus 16KiB native DATA,
is 72KiB/tx before other overhead (128KiB with two full replicas),
vs current 24KiB of DATA+D/tx. The current entire control stream
is only 38 pages (152KiB), of which H/D/C use 12, 4 are unused,
6 are enrollment, and 16 are fixed F banks. Four 28KiB banks alone
consume 112KiB, or 224KiB duplicated; the maximal ~8MiB S payload
requires ~11MiB per encoded bank. Not a near-stock-byte scheme.
Alternative coding can reduce expansion, but must solve durability
and safe reuse, not simply shorten CRCs.
A variant with an all-zero disposable native reserve and exact
ones-count can prove completeness in the same monotone model but
requires extra precleared disjoint windows and stable-zero
reclamation, plus roughly one additional DATA-sized zero write for
each recycled window. Zeroing the old target prematurely destroys
the currently selected data; zeroing after exchange changes the
verified native reserve-complement byte contract. Not admissible
as a transparent S optimization.

### C. Device-supported atomic data+decision container (promising if real)

Put NEW and the full independent decision representation in one
untorn atomic write unit, not two disjoint addresses in an unordered
group. If an explicit supported atomic-write operation guarantees
the entire cell recovers as either old or new, and FUA or a final
flush guarantees its durability before ACK, selection need not
wait for a separate DATA fence. The single write must not be split
into independently atomic pieces. Current 16KiB DATA + 8KiB D
replicas is 24KiB; a hypothetical 32KiB aligned supported power-of-two
cell can contain it. For broad S ranges an ~8MiB native payload plus
metadata would require a correspondingly larger capability or
fallback. No arbitrary atomicity of ordinary BIOs is assumed.

Requires a radically different enrollment layout: disjoint cells,
exact old/current/predecessor retention, native FILE mappings only
for DATA subextents, independent control authority, normal allocator
and bystander verification, a proof that a cell cannot alias old
selected data or an unrelated FILE. Current separate native DATA
extents and distant D slots do not form such a cell. On native
checkpoint, a 1KiB FILE with update sequence checks inside a 4KiB
physical group, or two FILEs across separate 4KiB groups, is not
an all-or-nothing transaction boundary; FILE/USA checks cannot
substitute for the atomic-cell guarantee or ordered HOME/C.

Relevant Linux mechanism: documented atomic-write limits and
alignment, atomic-unit min/max/boundary/max segments and actual
unsplit REQ_ATOMIC I/O, not merely a queue accepting 32KiB writes
([ext4 atomic writes](https://docs.kernel.org/filesystems/ext4/atomic_writes.html),
[iomap operations](https://docs.kernel.org/filesystems/iomap/operations.html)).
A software block atomicity layer such as
[BTT](https://docs.kernel.org/6.2/driver-api/nvdimm/btt.html) has its own
underlying ordering/recovery costs. It cannot be assumed free.
The matched QEMU regular-file virtio-blk baseline reports 512/4096
geometry and cache=none. No applicable atomic-group capability
covering DATA+D has been verified; the standard
[virtio 1.3](https://docs.oasis-open.org/virtio/virtio/v1.3/virtio-v1.3.html)
block flush and topology features alone establish no such guarantee.
No kernel path should enable this based solely on a successful
ordinary atomic-looking workload. A future opt-in path must require
and verify the actual capability; decline admission if absent.
A 32KiB cell also spends more than the current 24KiB/transaction
unless exact format/storage is further redesigned.

### D. Ordering transport / batching (preserve semantics, but not a breakthrough)

Linux's [writeback-cache control](https://docs.kernel.org/block/writeback_cache_control.html)
distinguishes REQ_PREFLUSH (preceding completed writes stable before
the flagged I/O) and REQ_FUA (that I/O stable on completion).
DATA completion followed by a contiguous two-replica D BIO with
PREFLUSH+FUA can transport two boundary events more compactly;
a device can emulate FUA using a postflush. On a genuinely
write-through device completed writes may already be durable.
These are transport choices, not replacing the required stable
order. Counting fewer explicit FLUSH requests is not demonstration
of fewer persistence events. Altering cache policy or the
host/virtual-device durability contract is not a matched result.

A real group-commit architecture can amortize two stable phases
over k independent outstanding operations: disjoint payload group
stable, exact ownership/decision group stable, then acknowledge
all successful members. It must handle overlap, barriers, rank,
failure and bounded group metadata without admitting a partially
committed overlap. The present 64 serial pwrite/fsync workload
has one available member (k=1) at each ACK; deliberately batching
across a returned fsync would weaken its contract. A concurrent
workload could benefit, but it does not answer the current serial
benchmark. Native ordinary metadata-only journaling or unjournaled
in-place writes may have different data guarantees; substituting
them merely to match ntfs3 is not assumed equivalent.

## Decision and plan

| candidate | exact one stable group? | obstacle in the present profile |
|---|---|---|
| unchanged D or larger checksums | no proof | identical-image counterexample / insufficient certificate |
| sector change witnesses | conditional | explicit per-sector atomicity, full record framing, later damage/refusal and capacity |
| monotone/full encoded redo | conditional | known-zero monotone persistence model, record size/reclaim and native ownership |
| real atomic cell | conditional | verified atomic unit covering DATA+D, new physical layout and safe reuse |
| FUA/preflush | still ordered two phases | device-dependent latency; count may change |
| concurrent exact group commit | two phases per independent group | serial fsync offers no extra members |

Do not merge the fences, introduce a checksum-based rollback,
add a weak durability mode under the same name, or report a new
ordinary benchmark as evidence for one-fence correctness. The
existing two-phase behavior stays untouched.

A defensible next architectural investigation is conditional:
(1) decide the exact allowed interruption/corruption/refusal model
and explicitly identify whether the backend provides a sufficiently
large atomic unit; if absent, decline the atomic path rather than
assuming it, and
(2) if an exact atomic cell is actually available, design a new
enrollment and record/reclamation format with a proof of old/new,
native ownership and C/HOME ordering, then only implement opt-in
and test matched ordinary workloads/native reopens. Alternatively
an explicitly chosen stricter device model can motivate the
sector-certificate or monotone-log research, but neither can be
silently substituted into current S. A separate concurrent group
commit benchmark can evaluate scalability without redefining
serial fsync. No crash qualification is established by ordinary runs.

For the specified generic device and existing safety requirements,
none of these currently warrants a new kernel change. The honest
result of the analysis is the specific lower bound/counterexample,
not hypothetical parity.
