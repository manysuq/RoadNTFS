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

## Qualified performance result: not the baseline

Normal module byte-identically restored. Diagnostic smoke 8/8 exact
(`tmp/packed-shadow-async-dsync-bench-suite-ftgxb5r4/matrix.csv`). Final
qualification 240/240 distinct successful samples, exit0, no excluded row:
`tmp/packed-shadow-async-dsync-bench-suite-qi9dav81/matrix.csv`, SHA256
`8832580ef12ce0952beaf486a723ef96d322641b9a32bbd90744603e8b6e9d6e`;
`tmp/shadow-async-bench-qualified240.log`. Guest source SHA
`182fcfcedba3a226d169c100c07a1171bcae614fce448b5b7fa1fa4d0eb9b0f9`,
script SHA `ebb592c7972d03a6d6be7acc37b2d6d116dab8d1a56cbe4c7dac1d9acf3e0066`,
module SHA as above before/after. Six randomized matched rounds, two
native run layouts (1/32), five equally seeded deterministic high-entropy
workloads (8×4 KiB, 8×16 KiB, 8×(4KiB+17) unaligned, serial 128 KiB,
disjoint 4 KiB walk), four modes using this exact normal module except
native ntfs3. Real O_DSYNC calls (not ordinary buffered acceptance), no
redundant extra per-call fsync/syncfs, includes complete unmount/clean drain.
Full exact raw/native verification every sample. Default TCG guest CPU
(no accelerated CRC dispatch asserted); this is matched guest elapsed time,
not physical media throughput nor whole NTFS feature parity. Strict recorder
preserves complete old/new DATA groups under the tested ordinary power-loss
model, native in-place write semantics are not equivalent in-flight atomicity.

Sustained + complete final drain, median milliseconds (lower is better).
The ratio columns are medians of six *paired* round ratios, not ratios of
medians. Win count is off-lock vs synchronous shadow.

| Workload | Runs | Adaptive | Shadow | Off-lock | Native | off-lock/shadow (wins) | off-lock/adaptive | off-lock/native |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| small | 1 |169.073|168.172|172.131|126.510|0.999 (3/6)|1.010|1.362|
| small |32 |172.667|167.582|168.949|129.068|0.992 (4/6)|0.989|1.330|
| wide8 |1 |192.106|197.767|197.597|132.252|0.984 (3/6)|1.029|1.435|
| wide8 |32 |195.993|202.657|193.868|147.576|0.940 (5/6)|0.984|1.289|
| partial |1 |182.896|191.840|187.199|131.147|0.994 (3/6)|1.029|1.451|
| partial |32 |186.180|199.397|192.288|144.719|0.957 (4/6)|1.029|1.339|
| serial |1 |126.882|138.536|129.788|57.395|0.933 (6/6)|1.018|2.272|
| serial |32 |131.322|139.613|132.469|75.908|0.947 (5/6)|1.013|1.747|
| walk |1 |104.268|104.606|103.010|52.286|0.990 (4/6)|0.988|1.976|
| walk |32 |103.941|105.639|104.539|53.234|0.998 (3/6)|1.020|1.962|

The improvement versus the synchronous *shadow* policy is real for serial
and some fragmented hot cases, not a robust general improvement over
plain adaptive. All 60 paired off-lock/native comparisons slower. The
normal experiment actually observed 103 durable epoch ACKs during captured
off-lock proof across the 60 off-lock samples (small 6+6, wide 17+16,
partial 11+11, serial 18+18, disjoint 0+0). Total captures 130, 118 witnessed
shadow retirements, 12 ordinary fallback captures. Thus the intended
concurrency mechanism was exercised, not merely a flag or a test hook.
Actual measured sectors for wide8 5192 adaptive -> 4688/4672 off-lock,
serial 5144 -> 4640, actual median FF 44 -> 43/41 and 38 ->37/37.
Sustained writes avoided do not guarantee elapsed improvement. On disjoint
walk both policies write exactly 544 sectors and 36 FF, native 384/17.

Warm total medians for serial off-lock 6.445/6.465 ms vs native
3.595/4.615; ordinary adaptive 6.272/6.176. No single-write parity.
The remaining serial/disjoint strict gap is consistent with the two ordered
persistence edges and full postimage journal/home costs; do not lower or
relabel durability, nor compare buffered ACK to durable native ACK. Keep
this independently verified new format scheduling experiment opt-in and
separate. Recommend the earlier hardened packed v1 adaptive highwater
baseline (`rust-ntfs-kernel-packed-final`, code d8080ef documented c8f827e),
whose proof and matched high-entropy results remain preserved; no main
merge. The new off-lock mode is not promoted, all binaries/proofs retained.
