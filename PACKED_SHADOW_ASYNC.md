# Packed v2 off-lock shadow-proof experiment

This isolated branch starts at the tested tuned packed v2, not main. The
experiment changes only retirement scheduling; the private anchor format,
strict two persistence edges for each acknowledged epoch, required covering
suffix fingerprints, native mapping proof, and full clean native handoff
remain unchanged. Explicit `experimental_redo_packed_shadow_async` requires
shadow retirement and overlap, and excludes ordinary and shadow fusion. It is
not a default or a production recommendation.

## Invariant and evidence

* Kernel source commits `e9789d3`, `66709ff`, `5420a68` (peer source originally
  `e4a50d2`, `a5a60f9`). Under mount serialization capture all committed
  record/certificate metadata and the exact occupied absolute pool (one or
  two modulo spans, including headers). Off-lock proof uses only a separate
  initialized snapshot and its owned bytes. The old live tail still pins
  every captured cell. New durable appends may use only old-free cells.
* Ready proof contains a whole-epoch retiring prefix and independently
  validated, existing durable covering suffix. At relock compare exact
  selected tail, slot, every captured Record and Cert, including the retained
  covering suffix; allow only a newly appended suffix. Recompute exact
  witness, counters, generation and publication slot. Consume readiness
  before tail write and flush. No new reuse on error. No-coverage proof
  uses the same captured bytes for ordinary HOME/checkpoint. Full final
  unmount/recovery always drains HOME, not merely shadow retires.
* Mount-owned initialized State 66824 B, Snapshot 71096 B, cache/snapshot
  unchanged bounded geometry. No live Rust reference outside lock. C
  checkpoint/proof flags are distinct; proof ACK counter means an acknowledged
  epoch while proof is outstanding, not an actual HOME I/O ACK. No
  deliberate test delay in normal or benchmark module.
* Pure `tmp/async-core-full.log`: 178 passed, two historical ignored. Four
  added tests: 12 exact tail cut cases + 12 warm guard recuts with durable
  appended suffix; no coverage ordinary HOME and stale capture rejection;
  full capacity and capture across modulo wrap incl headers; malformed
  captured header/readiness refusal before I/O. Shared old regression
  continues 54225 exhaustive and 20000 mixed frontier histories.
* Normal clean Kbuild/MODPOST/BTF `tmp/shadow-async-normal-kbuild.log`;
  SHA `75719ea0137e94e49e15772226fc18d430559a875bb02f4508e8d0cc08e89996`,
  preserved `tmp/binaries/packed-shadow-async-normal.ko`. Normal guest
  root `tmp/redo-packed-shadow-async-normal-suite-qmbng93g` and
  `tmp/shadow-async-normal-test.log`: mount option controls; 256-member
  exact small, wide, partial clean/native. Actual captures/retires/
  fallbacks/proof_ACKs respectively 4/4/0/1, 6/6/0/0, 5/5/0/2.
* Dedicated correctness-only delay module SHA
  `cee865238b14711588c5c2b757b8d8762ed6cfc5b497033f3f0df483e72613ea`,
  preserved `tmp/binaries/packed-shadow-async-delay-test-only.ko`.
  `RNTFS_TEST_EPOCH_QUEUE_DELAY`, `RNTFS_TEST_PACKED_SHADOW`,
  `RNTFS_TEST_PACKED_SHADOW_ASYNC`, no timing inference from delay.
  Root `tmp/redo-packed-shadow-async-delayed-suite-z01bkvju`,
  full `tmp/shadow-async-delayed-test.log`: actual durable A/B captured,
  C acknowledged during proof, then exact selected retired A tail required
  B and optional C while all raw HOME still original. Trace phases
  [72,8,72,8,8] sectors and five successful flushes: two new group
  payload/cert pairs and one shadow tail, no HOME. Actual tail WRITE EIO
  at 17224 preserves all three certificates; warm selected tail FF EIO
  (last of five traced FFs) stabilized before first HOME on same-device
  reopen. Disjoint snapshot actual [72,8,128,8] sectors, four FF and no
  shadow retirement, ordinary HOME. All exact native recovery and
  unrelated raw bytes; independently checked by peer literal parser/trace
  verifier. Normal module rebuilt byte-identically, delay markers absent.
* Pure full capacity/wrap applies to new path; actual new delayed pressure
  specifically proves concurrent append, tail failures, warm reopen and
  disjoint fallback, not an exhaustive new full-ring wait schedule. The
  older packed capacity suite separately verified full-ring actual
  waits/wakeup and recovery. No real volume, host mount/module or external
  publication touched.

The matched performance test must separately report actual normal proof ACKs,
physical writes/flushes, elapsed including final drain, native timings, and
limitations. A correct off-lock proof alone does not establish a speed win.
