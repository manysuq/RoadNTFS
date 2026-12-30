# Kernel-side prospective qualified-session SHADOW (stage only)

Starting checkpoint fd7b9ae937f1593e3abfaa784145720623854716. This adds an
isolated, drift-checked staged candidate on the exact previously tested
[joint-best](../standard-data-joint-best/README.md) control-transport
source. It is not a production patch or faster writable mode. The
existing real Standard code, earlier research candidates, validation
defaults, main, Strict/E2/Witness, and on-disk semantics are untouched.

This stage implements and tests the **shadow** of a future normal
filesystem session assumption, before attempting any validation reuse
in a kernel writer. A strict private-terminal ownership certificate is
not available on ordinary Linux block stacks, as shown by
[mediated backend analysis](../standard-mediated-nbd/README.md) and
[actual native host gate](../standard-native-gate/README.md). The normal
contract assumes no out-of-band raw writes, lower aliases or backing
changes while mounted, and all filesystem-internal mutators tracked.
It is not a strict terminal guarantee. Even this explicitly labeled
shadow path still executes the **entire old live validator on each
publication**, independently. There is no fast branch that skips it.

## Concrete integration and opt-in boundary

The separate stage.py derives the exact source manifest of
standard-data-control-transport, checks its pinned candidate hashes,
then augments three of its existing staged files and adds two headers.
The original generic mount code and all files in the repository outside
this research directory remain unchanged. The staged candidate itself
continues to require the pre-existing explicit synthetic Standard
DATA-only mount, fixed native enrollment, clean native initial state,
geometry and ordinary DATA-only restrictions. Those restrictions
are **not** evidence of strict terminal ownership.

The shadow would require both the read-only module parameter
standard_normal_contract_shadow (default false) and explicit mount
flag standard_normal_contract_shadow_no_raw_writers. A requested
mount flag without module opt-in rejects. Module parameter alone
does not activate it. A mount reusing an existing superblock with a
different choice returns -EBUSY, and the original reconfigure rejection
remains. Explicit standard_strict_terminal_session and
standard_normal_contract_fast options return -EOPNOTSUPP: no terminal
proof, no fast opt-in in this build. This is future lab interface
description, **not permission or instructions to mount a device**.

- standard_mount keeps every existing real native validation.
  Only after they succeed, when the dual shadow opt-in exists, it
  allocates bounded map+gate storage (up to 8192 pages, 64 KiB map),
  with a fresh nonwrapping module-lifetime incarnation. No authority
  yet, no persistent certificate. The per-mount mutex remains the
  existing serialization boundary.
- On the first legitimate buffered fixed-DATA publication, the ordinary
  full exact oracle and original per-member live physical resolver
  execute. Only after their success does the shadow build the **entire**
  target DATA map, even pages outside this first batch: for each
  logical page compare the native origin rphys and independent inode
  parser rntfs_lab_cached_alloc_piece with fully allocated B bytes,
  bounded aligned physical range, then validate the exact complete
  schedule for all duplicate physical slots. Full native protected
  ownership/control/bitmap/log constraints remain in the legacy audit.
  A bounded temporary seen bitmap establishes map distinctness.
  Save inode owner+sequence, freeze immutable map in private memory,
  qualify prospective authority once for this mount.
- On later publications evaluate prospective current authority, logical
  range and direct immutable page-to-physical lookup **before** the
  original exact live oracle, but never let that result skip or weaken
  the latter. Current scope remains fixed fully allocated DATA,
  original monotonic member checks and original borrowed writeback
  folio ownership/constraints. Compare every member of old live
  physical batch plan byte-for-byte (u64 exact positions) with the
  shadow map after the old audit. Disagreement or original rejection
  revokes this shadow; neither creates authority or allows lower I/O.
  An accepted prediction followed by old-oracle rejection increments
  disagreement/rejection counters. First map failure rejects before I/O.
- For a shadow match create a typed per-mount lease bound to exact
  batch pointer, member count, generation, serial, object/incarnation.
  The original wf_data sink separately checks that current shadow
  lease and its precise map again before any lower BIO; original
  range/physical overlap, buffer head, folio, BIO construction,
  completion and coherent cache checks are unchanged. Standard still
  uses the existing serialized synchronous wf_data (all its lower
  completions waited before return), not an asynchronous terminal
  gate. Shadow does not own BIO callbacks or folio refs independently.
- Track submitted -> all-completed -> fence-in-flight -> fenced ->
  publish distinctly. No acknowledgement before checked actual
  fence success. Existing standard_admitted and typed_buffered_commit
  success/error handling remain in their original order (batch
  folios released only after caller returns). On error, prior latch
  now permanently revokes any shadow authority under the same mount
  write_lock. Pending phase holds token until observed completion;
  no subsequent qualification on that mount. Immutable map/gate freed
  in existing quiesced teardown. Reopen requires the initial full
  audit and new scope; never reload a serialized certificate.

The portable session_gate.h represents the prospective *serial*
synchronous state transitions and map checks, not another complete
terminal lower-queue implementation. The actual host asynchronous
state/ownership tests from the preceding native-gate checkpoint
remain separate. No claim that normal raw writers are mediated or
that all ordinary lower block IO is controlled. The strict backend
cannot be made real solely by these mount flags or cached physical
mapping; the required truly private terminal backend remains unsolved.

The old live checks are materially expensive in dense warm g1, but
this shadow stage adds checks rather than removing them. The 127
prospective hits per 128 test publications show where future
amortization could be introduced and checked. That is not a time
measurement; no benchmark or ntfs3 parity claim. A fast normal
contract would require separate authorization of its threat model
and subsequent real matched synthetic tests, not automatic promotion
from these host results.

## Verification actually performed

Stage sources are reproducible from the base pinned manifest;
[staged-sources.json](staged-sources.json) records every SHA. Only
vfs.c, standard_kernel.h, pool_map.h augmented plus session_gate.h
and session_kernel.h. The other **49 original staged files are
byte-identical**, including Rust parser, actual native validator,
typed buffered commit and all other sinks. Source audit independently
projects the shadow additions out of standard_kernel.h and pool_map.h
and recovers the old exact writer and sink *byte-for-byte*. It also
asserts control/mount barriers, dual opt-in, remount rejection and
the real source order from prospective prediction through original
live audit, original physical resolver, typed sink/completion,
checked fence and publication.

Actual portable C17 tests ran on cloud Linux 6.18.64 x86_64 GCC
14.2.0-19 (optimized strict warnings, ASan/UBSan) and separately on
Pi development Linux 6.18.32-1-rpi aarch64 GCC 16.1.1 20260430,
optimized strict warnings. All transcripts byte-identical.
LeakSanitizer is disabled because its prior attempt in this cloud
tracing setup was unsupported; no leak check claimed. There are no
real sockets or block devices in these tests. The tests exercise:

- 128 repeated prospective serial leases, distinct batch/serial/
  incarnation rejection, checked-fence state, EIO/revoke/drain/
  generation-exhaustion negative cases. On the exact C state logic,
  deterministic guided pseudorandom **262,144 transitions**, 4,122
  permitted publications and 22,209 denied publication attempts.
  Every publication increment is asserted only in the current fenced
  state. This is a finite test, not exhaustive kernel concurrency proof.
- Complete maximum-size 8192-page fixed map, every direct lookup,
  32,768 per-slot negative address/alignment/bound cases, 8,191
  independently injected duplicate physical slots; reject each.
- The exact session_kernel.h adapter compiled as a **host-shaped
  shim**, not Linux headers. Eight cases: opt-in disabled/denied;
  128 shadow publications with 1 complete map build / 127 predictions /
  128 comparisons against the independently supplied mock old plan;
  full-map mismatch at an out-of-current-batch page and duplicate
  rejection; lower write/fence failure and revoke denial; old oracle
  rejection after a successful prediction; changed old live plan
  mismatch before sink. Memory-only fixtures and mock legacy results,
  no kernel BIO or native NTFS action. These tests are valuable wrapper
  control-flow checks, not a Kbuild or actual kernel guest result.

Reproduce in a separate research scratch directory (both stage
destination paths must not yet exist):
~~~sh
PYTHONDONTWRITEBYTECODE=1 python3 ../standard-data-control-transport/stage.py --out /scratch/new-base
PYTHONDONTWRITEBYTECODE=1 python3 stage.py --out /scratch/new-shadow
python3 source_audit.py /scratch/new-base /scratch/new-shadow
FLAGS='-std=c17 -g -Wall -Wextra -Wpedantic -Werror -Wconversion -Wshadow'
cc $FLAGS -O2 host_test.c -o /scratch/session-host-test
cc $FLAGS -O2 host_adapter_test.c -o /scratch/session-adapter-test
/scratch/session-host-test
/scratch/session-adapter-test
cc $FLAGS -O1 -fsanitize=address,undefined -fno-omit-frame-pointer host_test.c -o /scratch/session-host-asan
cc $FLAGS -O1 -fsanitize=address,undefined -fno-omit-frame-pointer host_adapter_test.c -o /scratch/session-adapter-asan
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 /scratch/session-host-asan
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 /scratch/session-adapter-asan
~~~

Cloud and Pi did not have usable Rust/kernel headers in the current
runtime (cloud previous signed Arch lab not retained). A normal
Kbuild-only restore was attempted using the exact previously
pinned signed Arch 7.3.8/Rust 1.100.1/GCC 16.2.1 package manifest
(86 dependency packages plus headers, no QEMU). The official
archive connection timed out obtaining the **pinned keyring's
signature**; retry of the same official signature endpoint likewise
timed out. No unverified package executed or extracted and no
alternative signer/source/bypass used. Thus no claim that this new
kernel stage compiles under real Kbuild yet; no module generated,
loaded or tested. No QEMU/sockets, no real device, no owner PC.

Next supported lab: restore the exact signed toolchain with all
SHA/signatures independently verified, stage in a fresh directory
and perform actual Kbuild from its isolated matching kernel headers;
verify compiler diagnostics, Rust/C stack/context/lockdep boundaries
and module hash. Before any experimental fast mode, run this shadow
only on fresh synthetic QEMU images in the *supported* environment;
reproduce matrix baseline, shadow, independently mocked expected-plan
mismatch on scratch, all existing native/raw oracle+stock RO readback,
checked ordinary write/flush EIO, incarnation/teardown/reopen. Require
shadow counters initial_maps=1, map_pages=expected, prospective
hits=N-1, full_compares=N, acknowledgements=N, mismatches=0 on normal
runs, or error latch and **zero premature ACK** on failures. Note that
even shadow success does not prove a strict mediated terminal backend.
Only an independently authorized fast normal-contract or truly
terminal-private path with those prerequisites could be measured.
Do not enable on an ordinary mounted or real device as a substitute.

Exact host transcript SHA-256 (optimized cloud+Pi and cloud ASan/UBSan):
17e9d954902f58d79b6d552b3256e85272f6418a6157b3204e76fa444755e7fb.
See [results-host.txt](results-host.txt), [source-audit.txt](source-audit.txt).
No benchmark, real Kbuild, kernel runtime or durable recovery claim.

## Follow-up kernel verification (30 December 2026)

The later [actual Kbuild and disposable QEMU checkpoint](KERNEL-RESULTS.md) supersedes the earlier infrastructure blocker only: exact signed Linux 7.3.8 toolchain restored, both modules built, 36/36 ordinary parity rows, 4/4 ordinary EIO and 2/2 no-write admission guests passed. No implementation/default changes, no fast or strict-terminal authority, no real medium. See the checkpoint and raw evidence for scope.
