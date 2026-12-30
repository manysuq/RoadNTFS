# Concurrent checked group-commit: bounded conditional proof

**Research only.** Follows #101's ring budget. No actual native LFS
multi-transaction producer, driver, runtime mount, direct DATA path,
actual SSD/Windows recovery, or new throughput benchmark. This models
only truly ready independent fsync requests and separate per-member
completion authority under an explicit hypothetical native provider and
exclusive writer/lock certificate. Normal dirty refusal remains.

## 1. Causality: aggregate throughput ≠ serial latency

Two causal persistence dependencies remain for any individual fsync:
qualified native terminal decision first, then exact HOME + successor
authority. If k independent fsyncs are **already ready at the same
coordinator boundary**, their phase-1 writes may share one checked device
fence; after verifying all decisions and that fence, their phase-2 writes
may share another. This is a conditional operation grouping, not a way
to omit an operation's own completion. Per-member latency still includes
both barriers, actual transport/CPU and any queueing. With k=1, nothing is
amortized except already proven checkpoint ring work. In a sequential
pwrite/fsync loop the next fsync is not ready before the previous returns;
do not wait for nonexistent future work. Thus this proposal **does not
solve serial parity with ntfs3**.

Freeze membership when the first eligible request can start. Do not start
a batching timer or delay a lone request to hit a target batch size. A
request that arrives while a group is in flight waits until the next
boundary, never inherits earlier submissions or receipts. Process the
ready FIFO prefix up to proven disjointness and reserved capacity; a
conflicting ready member stops this conservative prefix. Earlier unresolved
same-cohort fsync cannot be overtaken even if it is not itself ready.
An explicit dependency on another outstanding request also excludes it.
A pre-existing DATA error prevents readiness and belongs to that request's
own error result, not a group; real caller must resolve such an error before
later ordered requests. There is no intentional batching delay, but I/O,
checkpoint backpressure and conflicts can cause real queueing; if no
capacity can legally be freed, report backpressure/failure rather than
wait indefinitely for new members.

### Conditional arithmetic

One full ready group of k: two checked phase dependencies for k members;
aggregate base 2/k per member, not 2/k latency. With #101's modeled
separate checkpoint dependency fence + serial root A/B checks, add 3/K
per member if K consecutive acknowledged generations can be retired as a
batch. Illustrative nominal capacity S=N64, k initially pinned current
cohort authorities, no older extra pins, K=k·floor((64−k)/k). This is a
conservative whole-group budget before further obsolete-authority release;
actual reservation examines both modulo indices and protected generations,
not this scalar estimate. Native capacity or a cold pin can cut K, including
blocking entirely. The existing actual #100 ledger file has only 2 slots;
64 slots and independently owned actual native evidence units are proposals.

One separate abstract 4 KiB native decision + 4 KiB HOME + 4 KiB authority
per member is 12 KiB, before DATA, SI/FN/INDX, real NTFS checkpoint dumps,
other metadata, FUA/flush/device amplification. Group writes 12k KiB;
there is no byte saving inherent in sharing a fence. #101's conditional
checkpoint adds 16 KiB per K members; actual native may require more.
No observed packing of multiple terminals in one native tail, no actual
native multi-transaction space/reservation proof.

| Already ready k | Nominal K | Aggregate phase dependencies/member | Ideal aggregate members/s at 0.35ms/phase | Individual critical latency lower bound |
|---:|---:|---:|---:|---:|
| 1 | 63 | 2.048 | 1,395 | 0.70ms |
| 2 | 62 | 1.048 | 2,725 | 0.70ms |
| 4 | 60 | 0.550 | 5,195 | 0.70ms |
| 8 | 56 | 0.304 | 9,412 | 0.70ms |
| 16 | 48 | 0.188 | 15,238 | 0.70ms |

Uniform 0.35 ms per check and zero all other costs are **illustrative
conditional arithmetic**, not a device latency assumption or measured
throughput. Actual member latency may be much worse as batch transport
increases; checkpoint waiting and DATA/CPU are omitted. For 64 *already
concurrent* evenly full ready members, nominal modeled phase counts
131/67/35/19/11; for 16 members 32/16/8/4/2. These are not the historical
sequential tests and must not be used to claim a speed win.

Historical #94 [pinned actual measurement analysis](../standard-native-pin-budget/budget.json)
(SHA-256 9fbaa3453d91ae064987372178c2911605230c5e8517edaecc952d679e1130b4):
64 sequential scattered pwrite operations + individually grouped fsyncs
(64 g1, 16 g4), stock ntfs3 65/17 flushes, existing Road 66/18; stock warm
medians g1 sparse/dense 85.45/94.93 ms, g4 sparse/dense 54.37/50.25 ms;
best existing Road 125.27/136.25 and 65.49/67.66 ms. Different recovery
semantics. Those are **serial fsync group counts**, not concurrent offered
work. At k=1 the modeled budget is still ≥128/32 causal dependencies before
retirement, versus stock's 65/17 measured flushes if each dependency maps
to an actual flush. Stock itself could coalesce concurrent writeback, so
aggregate model must eventually be compared to matched offered concurrency,
not historical serial stock. No new QEMU performance test attempted.

## 2. Readiness, ownership, reservation and disjointness

- Exact physical full-cohort read/write footprints before admission;
  distinct logical inodes alone do not prove independent FILE or INDX
  writeback. Distinct whole 4 KiB write ownership, no W/W or either W/R
  overlap, no same-cohort ordering conflict. Shared immutable pinned reads
  can coexist. Actual root/map/extent identity and all FILE_NAME, SI,
  directory and allocation dependencies must participate. The scope tokens
  in the standalone model stand in for these separately checked footprints.
  Global native journal writer/allocator is serialized separately; a
  common writer must prove real multi-terminal reachability, not assume
  all independent homes imply independent log writes.
- Retain exclusive device and reserved inode/extent locks for every group
  member and the coherent footprint/version throughout mutation. No
  assumption of kernel owner, allocation or writer exclusion. #100 proved
  allocation identity, not exclusion; actual VFS/pagecache policy remains
  unresolved. Exclusion loss blocks publication or ACK. Revalidate exact
  anchored snapshot, frozen ready set, member identity, disjointness,
  unique attempt token and all reserved expected wire bytes before mutation.
- Before *any* member's native phase, reserve consecutive generation IDs
  for the whole selected group and ledger/native slots/actual native
  space + independent checkpoint capacity. No partial unreserved commit.
  If capacity cannot fit all, shrink to the eligible prefix before writing;
  process remaining ready requests at next boundary. #101 proof of abstract
  modulo/retirement applies; preserve both retained roots' references and
  all dependencies. Live current authorities for **every cohort**, not just
  newest served inode, also remain pinned, conservatively including their
  native evidence. Freeze/reconcile all affected state before next admission.
- Important new capacity counterexample: ledger/native S=N6, three cohorts;
  after repeated updates to only cohort 2, current generations (0,1,5).
  Even independently certified new checkpoint anchored at 5 cannot retire
  live cold authorities 0/1. There are three physically unprotected slots,
  but next monotone generation6 wraps to slot0 occupied by live authority0.
  Cannot advance by arbitrary free-count or skip a physical slot. Refuse
  even though some slots are empty. A separate verified fixed per-cohort
  stable authority index or durable carry-forward/reanchor may improve this,
  but needs actual allocation/context/rebind proof, not an invented log
  record or silent authority loss.

## 3. Shared fence is not somebody else's ACK

Use distinct one-use coordinator attempt tickets under an externally
unique exclusive lease identity, never replay a receipt from an older
attempt or lease. The model issues monotone tickets, spends each once,
refuses re-use, and binds batch token to owner/device/lease/head/time,
request ids and selected generation order. Actual lease identity must be
unique across restart; do not persist or manufacture old completion
receipts. Each member has exact distinct submission IDs for terminal,
HOME and authority, bound to group, phase, device, member and operation
identity. Its own writes must be submitted and successful completion
observed before the shared fence issue, and its exact IDs present in that
fence's covered set. The model denies duplicate receipts, missing IDs,
late completion, wrong device/phase/batch/lease, and unknown extra
membership. A real device-layer ordered fence receipt with these semantics
must be proven; an arbitrary flush returning success does not imply it.

Phase 1 may advance HOME only if **all** selected native terminal decisions
are independently reachable, contiguous, and each has its own checked
receipt covered by the same successful phase1 fence. Any local phase1
error, shared fence error, unknown/global error or gap freezes group, with
no original ACK and no HOME mutation. Even if an errored terminal actually
persisted, recovery may later resolve a qualified unacknowledged prefix.
If a later complete terminal exists beyond a missing/torn earlier one,
quarantine all related evidence; cannot infer later reachability or safely
overwrite it merely because one record parses. Actual native LFS tail
append/group writer across pages, checkpoint and contiguous restart proof
are missing; #98 was exactly one bounded transaction. Our decision records
are **abstract synthetic evidence**, not native LFS fields or opcodes.

Phase 2 may submit the independent exact HOME+authority successors only
following the verified common phase1. One shared checked fence only after
verified per-member submission/completion identity. Per-member ACK needs
its own terminal receipt, its own HOME and authority completion receipts
covered by that precise phase2 fence, independently verified exact
postimage, own DATA obligation satisfied and no own error/readback/errseq
failure. The model allows local *known scoped* phase2 write error to affect
only that member if other members remain exact/disjoint and whole shared
fence is successful with no unknown error. If error scope is unknown (real
block/errseq handling may not isolate it), fence failure/global unknown
error poisons whole group: no ACK from raw bytes alone. A failed member
may have persisted bytes but never receives success. Freeze group until all
qualified decisions reconciled before new mutation; successful other
members' ACKs do not free their predecessor evidence. Live completion set
is delivered once only; repeat delivery and recovery do not synthesize
old ACK. No claim that error scoping or actual receipt membership is
implemented in Road's current kernel path.

## 4. Crash and retirement conditional model

Independent anchor provider is a required input, with actual stable head,
current cohort authorities, both retained root/epoch refs, exact protected
record hashes and checkpoint banks. Not a complete native provider, not a
trusted full OLD HOME. Recovery function takes that qualified anchor and
actual abstract media arrays only, **not prior volatile Batch object**.
It scans synthetic terminal generation order and decision bindings to each
current predecessor authority. Complete contiguous terminal prefix may be
reconstructed using #99's independent full cohort recovery prerequisite;
HOME arrays here are deterministic abstract OLD/NEW tokens, not NTFS
FILE bytes. Require old/new whole 512-byte sector families, derive exact
successor authority and HOME. Existing protected evidence survives. A
qualified prefix can be repaired and independent reconciliation certified
only once its exact bytes persist. A gap with valid later orphan terminal
blocks, no release or ACK. Foreign/unexpected future ledger/native state,
unqualified home, missing live predecessor or wrong anchor refuses. No
new admission until every qualified member recovered and independently
reconciled, including errored members; recovery doesn't manufacture receipts.
Unknown/torn native roots or dependencies remain fail-closed in #101.

Wrap and checkpoint gates consume a separate abstract provider certificate
that both root publications/dependencies have completed and can legally
retire; do not create real NTFS roots or erase ledger bytes on that basis.
Actual #101 abstract dependency bank publication/resume applies, but this
model uses its conditional outcome, not a new proof of native certificate.
Only generations outside both retained reference sets and all live current
cohort pins become reclaimable. Capacity must also retain dedicated
checkpoint reserve. Explicit stale anchor, mixed epoch, missing certificate,
missing bank, revoked writer/locks and malformed reservation refuse.
Whole old/new sector cuts here are mathematical assumptions, not hardware
atomicity or actual native restart tests.

## 5. Independent proof results

Deterministic Python model and separate exact-state/set/receipt oracles:
- Ready boundary cases including one immediately ready followed by later
  requests, immutable shared reads, W/R conflict, same cohort prior request,
  explicit dependency, DATA failure, forged late/conflicting membership,
  unique ticket/lease, capacity and checkpoint gate. No artificial batching
  wait or failed request overtaking.
- For k=1,2,4,8,16 exhaustive **65,814** abstract terminal subset patterns
  against independent contiguous bit-prefix oracle; **421** actual distinct
  raw-media subset cases executed (all through k=8; all prefixes and single
  missing/full, deterministic mixed k=16). A gap is BLOCKED, never ACK/reuse;
  exact qualified prefix reconstructs without volatile group plan. Local
  phase1 error on each member blocks HOME even if all actual terminal
  bytes complete.
- **65,814** exhaustive pure per-member scoped phase2 error subsets using
  the same eligibility predicate, independent expected set; **50** actual
  complete-media receipt subset executions through representative k=16.
  All actual raw/receipt cases verify their own exact postimage. Missing own
  coverage, late/duplicate/wrong/foreign/device/phase/lease/attempt, failed
  or unknown shared fence, own DATA/readback error deny as appropriate;
  exact success set delivered once. Zero false ACK.
- Two-member actual abstract sector proof: 65,536 terminal page mask pairs
  (36,864 OLD, 16,384 REPAIR, 12,288 BLOCKED gap; 16 unique byte states);
  65,536 HOME×authority masks per member while other complete (2,048 complete
  masks, 63,488 partial; 32 unique each); 256 simultaneous joint corner cases.
  Exact independently expected ACK sets and reconstructed cohort bytes,
  no referenced predecessor overwrite. Mask duplicates counted but unique
  raw states deduplicated by exact bytes. This is not exhaustive Cartesian
  product of all error and sector patterns for sixteen members; predicate
  factorization relies on proved disjointness and raw cases.
- Six capacity/concurrency cases including native slots smaller than ledger:
  **87 batches / 396 abstract member ACKs**, 22 conditional checkpoints,
  18 ledger / 21 native modulo wraps, 838 explicit referenced evidence
  preservation comparisons, 15 truncated batches. The waiting ready
  remainder is processed at next boundary with conditional checkpoint,
  rather than deferred forever. Cold pinned-capacity counterexample
  explicitly refuses; no silent rebind. Stale initial anchors after wrap
  reject. Reconcile only exact complete media and supplied independent
  certificate; recovery is no original ACK.

These are finite model checks, not formal arbitrary-fault or real storage
proof. See results.json and budget.json. The actual native active checkpoint
and independent terminal prefix provider, native reservation through wrap,
complete mixed-cohort authority map and true OS writer exclusion remain
unknown. Future real concurrent benchmarks require matched independent
workloads and same durability contract. **Serial parity still not solved.**
No production code, runtime or main change and no desktop/VM/device test.

## Reproduction

From the repository root, Python 3 standard library only:

```sh
sh research/native-si-group-commit/run.sh
```

This compares deterministic independently calculated proof and budget
JSON only. No external sources or physical filesystem access.
