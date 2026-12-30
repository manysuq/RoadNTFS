# Native terminal gate: O(1) authority, not O(1) I/O

Research checkpoint starting from a1be49ca387f780b448c49b05b00c4252d4b6df7.
This is a concrete C17/pthread host API and actual native test harness,
**separate from the production and staged kernel writers**. It follows
the [exclusive-owner model](../standard-exclusive-owner-model/README.md)
and [mediated NBD investigation](../standard-mediated-nbd/README.md).
No RoadNTFS writer, mount option, default, on-disk contract, E2/Strict/
Witness path, or real disk is changed or exercised. No socket workaround.
This is not a kernel module, performance benchmark, power-cut recovery
test, or general NTFS qualification.

## Two different trust contracts

| Strict private mediated terminal backend | Ordinary filesystem mount contract |
|---|---|
| A trusted terminal object really owns the underlying storage, not merely an upper block-device mapping. Every mutation (including unknown, lifecycle and control operations) enters its gate before lower submission or is impossible. | The filesystem assumes coherent and exclusive filesystem ownership while mounted. Administrators do not write raw underlying bytes, change backing/mappings, access the same region through another writer, or otherwise violate the mounted filesystem contract. Its own mutators must still enter the gate. |
| A generic request cannot manufacture typed-owner provenance by holding a mount, matching a device ID, submitting a standard BIO, or using the same NBD connection. Invalidations at the terminal gate establish that exact initial evidence is current. Normal Linux holders and upper dm/loop/NBD mappings alone do **not** establish this requirement. | This is a declared **assumption** about the environment, akin to a normal filesystem, not a Linux holder proof. An unmediated administrator may alter protected state without the filesystem observing the change, invalidating the assumption. This does not mean ordinary ntfs3 is inherently untrustworthy under its intended contract. |
| On a genuinely owned private backing, a current certificate can be amortized across fixed DATA publications without re-reading all protected native bytes. The generic mediated unknown path invalidates first and drains. | The same optimization is logically valid **conditional on the stronger environment assumption being obeyed** and all internal mutations being tracked. Out-of-contract raw changes are not covered. It is not authorized to enable this weaker adversarial guarantee or change the default here. |

The stock ntfs3 code distinction and exact Linux holder/partition/dm/
loop/NBD source analysis remain in the previous research README. In
particular, the historical Standard writer checks final explicit flush
status; no fence checking is removed in this prototype.

The common host mechanism supports both labels only on its own newly
generated synthetic regular file. It has no production mode-selection
or device-opening interface. A deliberate **test-only** routine emulates
violation of the second contract on this same synthetic tempfile; the
strict label rejects that routine. The negative control qualifies the
fixture, changes protected bytes outside the gate, then submits the
original certificate and a permitted DATA plan. The O(1) gate cannot
see the unmediated corruption and acknowledges the planned DATA effect.
The independent whole-image oracle sees the corruption and the next
full protected scan rejects it. This is the expected counterexample
to treating an ordinary mount as a strict exclusive-owner certificate,
not a valid strict publication.

## Actual host API

gate.h and gate.c expose opaque backing/gate objects. The implementation
only creates a fresh 1 MiB synthetic regular tempfile, unlinks it
immediately, checks regular-file type, link count zero, and FD_CLOEXEC.
There are eight nonoverlapping PAGE_BYTES DATA slots at fixed physical
offsets. The rest of the generated image is protected reference bytes.
There is no caller-supplied path, fd, disk device, socket, mountpoint, or
NTFS image. The test controller is trusted and the only descriptor
owner. This is not a sandbox against hostile same-UID ptrace/proc,
administrator, kernel or storage operators. One gate may be live on
the backing in the controller process; lifecycle callers must be
quiesced before destroying the gate/backing. No cross-process sharing
of a live backing is supported. The crash test deliberately transfers
the backing to a child with no parent gate, waits for its exit, then
reopens in the parent; there is never a concurrent writer in that test.

A certificate binds the backing session incarnation, non-wrapping
generation and scan serial. Incarnation is process ID, non-wrapping
process-local serial and 128 OS-random bits; the token is not persisted
or used as a host privilege credential. New gate creation has **no**
certificate. Within the trusted API, exact object ownership and monotonic
identifiers are the basis; random identity is an additional practical
cross-process discriminator, not a mathematical cryptographic collision
proof or substitute for object lifetime/authority. Generation exhaustion
latches off authority; no wrap. A fresh qualification in the same
generation supersedes its earlier scan serial.

- **Qualification** (O(protected bytes)): under a short authority mutex,
  require idle gate and zero pending unknown mutations; enter QUALIFY,
  invalidate old certificate. Outside lock perform actual full exact
  pread comparison over all non-DATA bytes. Unknown writes reject
  while QUALIFY, including after revocation until the scan returns.
  Publish certificate only if generation/phase still current and
  full exact comparison succeeded. This fixture has a known static
  DATA layout; it does not pretend to parse NTFS native mapping.
- **Prepare and admit:** gate_begin copies a bounded plan outside the
  lock. Every member is a slot in the qualified fixed DATA map, no
  duplicates, and the original source bytes are copied into an
  inaccessible retained private plan. The caller must not concurrently
  mutate its own input memory during this call. Under mutex, compare
  certificate IDs/phase/pending count, reserve a fresh lease sequence,
  attach the immutable plan. No protected-byte comparison in begin.
  Full plan preparation is O(pages plus copied bytes), not O(1).
- **Typed submit**: the trusted caller uses lease + declared plan index.
  The gate checks IDs, phase, range index and submitted bit in O(1).
  Before dropping the lock, consume the declared member and hold its
  in-flight reference. The immutable plan/payload stays alive until
  all completions drain. Actual pwrite runs outside the lock. A
  partial/EIO result revokes, and only a full successful return earns
  a completion. Separate worker calls can make actual lower I/O
  concurrently; no global authority lock across lower operations.
- **Unlabelled mutation**: while scan/lease/fence/drain exists, reject
  before any pwrite. While idle invalidate and increment generation
  *before* admitting lower mutation and acquire a pending count.
  A concurrent qualifier cannot pass until every admitted external
  write has finished. Even a failed/short mutation invalidates; a
  short result can physically change some bytes.
- **Checked fence**: submit fsync only after all declared members
  successfully complete; reserve fence-pending under the authority
  lock, run actual fsync outside it. Unknown mutation remains rejected.
  Only successful fsync with a still-live lease becomes FENCED.
  A separate publication call checks current token, complete bitmap
  and fence state; only then increments effect-ACK and releases plan.
  Preserve the session certificate only after known fixed-DATA effects.
- **Revocation and drain:** error, cancellation or explicit revoke
  clears certificate and advances generation. Outstanding owner lower
  writes/fence may still complete or modify approved DATA; their plan
  remains retained until *all* complete. No new qualification, unknown
  admission or replacement while draining. All revoked handles fail.
  No rollback from a partial data write is implied. A caller entering
  publish prematurely cannot receive an ACK. Closing an abandoned
  session destroys authority; a new session must qualify afresh.

The authority lock is held for bounded state transitions; this host
mutex implementation uses bounded allocation/free metadata and is not
a transplantable kernel spinlock. The actual submit/scan/fence barriers
are before lower syscalls in the executing worker, not tracepoints
inside hardware. The test demonstrates a second thread can make a
rejected gate call while those workers are blocked **outside** the
authority lock, so the state lock is not held across the lower wait.

## Concrete integration path, not implemented in the existing writer

Use the existing staged narrow Standard fixed DATA-only candidate as
the source-level reference, not production edits. Its base
[standard_kernel.h](../standard-data-only/standard_kernel.h) defines
standard_mount, standard_setup, standard_publish_locked and
standard_shutdown. [stage.py](../standard-data-only/stage.py) gates
the existing typed buffered commit onto standard_publish_locked, denies
other raw/redo sinks, freezes SI updates, retains standard_admitted and
requires wf_data's exact admitted physical plan. The cumulative tested
configuration is described in [joint-best](../standard-data-joint-best/README.md):
complete native origin census and bitmap key, protected control/home
state, checked native empty-log read, exact live MFT schedule and
independently checked physical DATA mapping. No change to this path.

If a separately qualified terminal gate is implemented in kernel:

1. Acquire exclusive terminal-object identity and close mutation
   admission before the mount-time exact native scan. The existing
   checks (home/boot/control, native initial binding/enrollment, clean
   state, native $LogFile, full MFT ownership census, bitmaps, exact
   mapping/owner sequence, geometry) must all pass in that same
   scope. Hold lower pending counts through real completions. A raw
   vda/virtio driver-name check, UUID, holder, or stale stamp is not
   the proof. A failed gate claim must fall back to the original
   exact-admission path or reject, not become writable authority.
2. Build an immutable bounded logical-page -> physical-range
   schedule from the *same* successful complete native audit.
   For this fixed fixture, a bounded direct-array schedule can
   give O(1) per-page range lookup with checked index/extent/end.
   General runlist extent lookup, allocation, fragmentation,
   mutable metadata, SI/timestamps and namespace operations are
   different (often O(log extents) or more) and are not solved.
   Initial creation independently checks rphys and native
   rntfs_lab_cached_alloc_piece results, owner/sequence, no protected
   overlap and no physical collision. Every writable range must be
   covered precisely. Don't substitute a hash or unvalidated cache.
3. Attach a typed lease to standard_publish_locked before admitting
   DATA. Preflight all original batch constraints, retain immutable
   physical member plan, folio pins and exact completion accounting.
   The existing wf_data admission/sink must consume this typed plan,
   not confer authority just because standard_admitted points to
   the batch. All lower submitting routes must go through the terminal
   gate or be unreachable. Retain the checked fence/success latch
   and complete borrowed folios only after lower completions and
   checked publication. Current mount write_lock and lockdep/context
   requirements are not automatically transferable: explicitly review
   lock order, callback lifetime/refs, BIO split/merge, memory reclaim,
   teardown and spinlock-vs-sleeping context. Drop/free plan
   references outside spinlock, not like arbitrary host allocations.
4. Unknown native metadata/control mutations, recovery/suspend/remap/
   removal, lower errors and shutdown synchronously invalidate before
   any lower submit or reject. Keep the lease/drain closed until all
   in-flight writes and fence complete. Requalification is a full
   fresh native scan with no pending unknown operations; crash/reopen
   starts with no in-memory certificate. Never trust a certificate
   serialized in the filesystem or use success from an older session.
5. First implement in a separate supported synthetic terminal backend
   with private storage and explicit typed route (not a top-layer hook
   on an accessible ordinary Linux device). Shadow the old *full*
   validator independently for every experimental publication and
   reproduce negative controls, actual alias/unknown paths, EIO,
   independent native/raw validation and reopen in an authorized
   virtual lab. A RAM-only synthetic device demonstrates ordering,
   not real persistence. To qualify persistence use a genuinely
   private persistent backing and actual checked lower error
   propagation; crash/recovery and storage semantics require
   separate evidence. Only after correctness evidence go to a
   matched comparative benchmark, with full scan and mount costs
   reported separately. Any ordinary mount-contract optimization
   requires separate explicit owner approval of its changed threat
   model; do not make it the default or silently reinterpret it.

The hot-path complexity in this host prototype is one constant-time
certificate/lease/phase/bitmask check per operation and bounded linear
work for the declared DATA plan/payload. It deliberately does not
claim a constant-time write or zero-copy production Rust path. FS
initial qualification, fsync, lower I/O and memory work remain. In the
historical joint-best real synthetic benchmark the dense g1 live
census phase alone had median 47.73 ms for 64 publications, so
amortizing a proved immutable session targets a material CPU cost.
This is motivation, not an extrapolated speed result or parity claim.

## Actual cloud results and reproduction

Linux 6.18.64 x86_64, Debian GCC 14.2.0-19 on 2026-12-30 UTC. Sources
written to the Pi development checkout and copied byte-for-byte to
the isolated cloud. Cloud QEMU/socket restriction remains respected:
no socket/block device/VM creation in this stage. All pwrite, pread,
fsync, pthreads, pipe/fork/_exit and full-image oracle checks ran
on the cloud against newly created synthetic regular files. The fork
case really exits its child process without closing/flush/publication
after one successful lower write; the parent's independently retained
synthetic backing is checked and fresh gate rejects the obsolete
certificate/lease even if the replay probe delivers their bytes.
This is **process interruption**, including possible still-cached
bytes, not a host crash, power loss, native log replay or media
durability result. The ordinary reopen test separately closes an
abandoned in-memory session without a fence. Neither accepts
persisted authority.

Reproduce from this research directory in an explicitly authorized
isolated host test environment:
~~~sh
FLAGS='-std=c17 -g -Wall -Wextra -Wpedantic -Werror -Wconversion -Wshadow -pthread'
cc $FLAGS -O2 gate.c test_gate.c -o test_gate
./test_gate
cc $FLAGS -O1 -fsanitize=address,undefined -fno-omit-frame-pointer gate.c test_gate.c -o test_gate_asan
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 ./test_gate_asan
cc $FLAGS -O1 -fsanitize=thread gate.c test_gate.c -o test_gate_tsan
TSAN_OPTIONS=halt_on_error=1 ./test_gate_tsan
~~~

The final optimized run, 20 further optimized repetitions, ASan/UBSan
and TSan produced **identical transcripts**, no compiler warnings,
address/undefined-behavior/thread sanitizer diagnostics, and
22 passing cases. LeakSanitizer was attempted in an earlier run but
reports that cloud tracing/ptrace prevents it operating. Leak
detection is explicitly **not verified**; this did not prevent the
unaffected sanitizer checks. A preliminary TSan run emitted duplicated
inherited buffered stdout at child exit; the final source flushes
stdio before fork and the final transcripts match exactly.

Per contract, the amortization test is **128 checked publications
after one actual full exact protected scan of 1,015,808 bytes**,
256 actual pwrite calls and 128 actual fsync calls, 640 successful
O(1) authority checks (one begin, two submit, one flush, one publish
per publication), plus one intentional stale-token rejection.
Immutable-plan source buffers are overwritten by the caller after
begin; the full raw image matches the original copied plans,
including the unchanged protected bytes. No performance number or
comparison with ntfs3 was measured here.

Across all 22 cases, results-native.txt records **265 checked effect
ACKs**, of which one is the intentional out-of-contract
unmediated-mutation counterexample. Every real rejection/error/
revocation test that would otherwise risk premature publication
asserts zero false ACK. The suite also verifies:
- two simultaneous owner lower submissions completed out of order;
  unknown admission remains blocked while scan, submissions, actual
  fence or completed-but-unpublished lease exists;
- revocation while multiple lower writes, a fence or a scan are
  outstanding, and after successful fsync before publication;
- two outstanding unknown mutators invalidate synchronously before
  lower submit; partial/failed generic writes still invalidate;
  qualification after protected change rejects, after permitted
  DATA change requires a fresh complete scan;
- owner write EIO, partial actual sector write, checked flush EIO,
  duplicate/invalid range plan, incomplete flush;
- cross-lease, same-generation superseded scan and cross-session token
  rejection, monotonic generation exhaustion;
- process exit/reopen and independent full-image comparison.

Fault switches inject write/flush EIO before those syscalls, and the
short-write test really writes only 512 bytes and reports EIO.
No physical device or hardware fault is simulated. The whole-image
oracle reads actual backing bytes after quiescence and constructs
expected bytes separately from the gate's admitted-plan accounting.
The native code and ordinary labels are intentionally not exposed
as a production mode. All preceding RoadNTFS writer evidence stays intact.

Exact SHA-256:
- gate.h: c7653c024f9e1b3870a7cdb5ffbb919313bb49922af3d889e0cd4dca4a8f979e
- gate.c: ee991b88c0bc39bc963d420564a2776a7cce86c8984694351061d13b1a8e37b8
- test_gate.c: 1be65952cc731c591aa6b30e0e79e702818b48148f343007fabf6e123787a206
- results-native.txt (also ASan/UBSan, TSan and 20 repeats): 4d875d8aa317207760ff64dbc078b4da89472ad9ac5eafac0a2cba43fbc8f6ca
