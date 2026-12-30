# Amortized authority ring and bounded checkpoint-retirement contract

**Research only.** Follows #100's two-slot placement/retirement research.
This is a finite **abstract** media/allocator and dependency model, not
native NTFS LFS records, an actual checkpoint producer or production code.
No mounted filesystem, device, Windows VM, actual recovery, or new
performance benchmark. Two independent prerequisites remain unimplemented:
actual native reader/writer/restart certification and genuine device +
reserved-file writer exclusion. Do not remove ordinary dirty RW refusal.

## 1. Causal phase and capacity budget

One serial acknowledged bounded SI update has two dependencies in
#98/#99: qualified terminal publication must be durable before HOME+new
authority can safely persist. Preceding authority must already be durable.
A ring **only** amortizes retirement; it cannot change that causal relation.

Let S be the count of separately owned, independent 4 KiB authority slots
(excluding immutable enrollment header); N the count of **abstract**
pre-reserved native transaction-evidence units; H the independently
qualified highest current generation; F the oldest required anchor of
either retained root, including old checkpoint pins. Conservatively hold
the whole interval F..H and both roots' native checkpoint dependencies.
Then maximum newly admitted generations before retirement is
`min(S,N) - (H-F+1)`. In a quiescent epoch with both roots anchored at H
and no older dependency, K = min(S,N) − 1. A pin at H−1 reduces it by one;
pins older than that can keep the ring full after an otherwise successfully
published new root. Never treat a higher epoch/LSN as sufficient
authorization to reuse a slot. The next physical ledger **and** native
index must both be absent from every retained generation's modulo index set.

An actual allocator must reserve native record/checkpoint space and
qualified retention dependencies as well as the ledger slot **before**
mutation. The abstract model uses a separate preallocated native
transaction ring and two checkpoint dependency banks of two whole units
each; current bank retained until both roots advance, inactive bank always
available even when transaction ring is full. None of these invented
abstract units is an NTFS operation or permission to write unused journal
bytes. Actual native LFS packing, log wrap, OAT/DPT/transaction dumps, page
headers, tail rollover and checkpoint dependency reservation remain unknown.
For perspective, in #97's precise observed tail with next offset2568 and
#98's 304-byte SI+Forget pair plus 48-byte safety suffix, the simple same-page
space arithmetic allows at most four such pairs before the suffix. This
is **not** evidence four sequential native transactions can actually
be generated or recovered there. Only one bounded producer transition
was independently qualified. A larger external ledger does not increase
native log capacity.

The prior #100 actual allocation was just header+two 4 KiB slots. Larger
S in this model is a capacity proposal, not proof larger files are actually
allocated/exclusively reserved. Real physical 4 KiB failure-domain
independence and writer exclusion remain assumptions.

### Concrete conditional budgets

#99/#100 one tail + home + independent full 4 KiB slot = 12 KiB logical
metadata writes/transaction, ignoring other selected metadata/application
DATA. Header+(S slots) consumes (S+1)×4 KiB ledger allocation. Native model
N evidence units additionally reserves 4 independent dependency pages across
two banks (not including root copies). This model checks new dependency bank
durability **before** root A, then checks root A before root B. C=3
checkpoint phase dependencies and 2 dep + 2 root page writes = 16 KiB
per modeled checkpoint. In the hypothetical favorable case of already
durable dependencies or a separately proved co-publication before root A,
the root-only lower accounting is C=2. Actual native checkpoint may require
more phases or bytes. The two-phase operation can ACK before retirement
but new admissions wait if full. Initial authority bootstrap is one extra
phase; final clean close not modeled.

Steady serialized phase dependencies per transaction are `2+C/K`.
Per-transaction metadata bytes in this specific model are
`12288+16384/K`. Finite n-operation sequence starting with existing
predecessor and no required final checkpoint: `2n+3*floor((n−1)/K)`.
No CPU or DATA cost is included. Reproducible [budget.json](budget.json)
recomputes the table from pinned historical measurements and explicit
formulas, including idealized latency scenarios and independent native
capacity constraints.

| S / N | K | Ledger allocation | phases/tx (C=3) | n=64 / n=16 phase counts | Avg metadata KiB/tx |
|---|---:|---:|---:|---:|---:|
| 2 / 2 | 1 | 12 KiB | 5.000 | 317 / 77 | 28.00 |
| 4 / 4 | 3 | 20 KiB | 3.000 | 191 / 47 | 17.33 |
| 8 / 8 | 7 | 36 KiB | 2.429 | 155 / 38 | 14.29 |
| 16 / 16 | 15 | 68 KiB | 2.200 | 140 / 35 | 13.07 |
| 32 / 32 | 31 | 132 KiB | 2.097 | 134 / 32 | 12.52 |
| 64 / 64 | 63 | 260 KiB | 2.048 | 131 / 32 | 12.25 |
| 128 / 128 | 127 | 516 KiB | 2.024 | 128 / 32 | 12.13 |
| **16 / 4** | **3** | 68 KiB | 3.000 | 191 / 47 | 17.33 |
| **64 / 8** | **7** | 260 KiB | 2.429 | 155 / 38 | 14.29 |

For illustrative uniform 0.35 ms per checked phase, zero other costs,
S=N=16 ideal serial fsync-group throughput ceiling is 1,299 groups/s
(1000/(0.35×2.2)); S=N=64 is 1,395. This is hypothetical, not a measured
marginal flush latency or real device prediction. A fence dependency need
not equal one physical flush in a future implementation; this is precisely
why the physical historical flush counts below are a conditional comparison,
not an assertion that the ring generated any I/O.

Historical already-executed #94 analysis of counterbalanced #93 QEMU TCG
matched 64×16 KiB pwrite (1 MiB) cases, [pinned budget source](../standard-native-pin-budget/budget.json)
SHA-256 `9fbaa3453d91ae064987372178c2911605230c5e8517edaecc952d679e1130b4`:

| Workload | fsync groups | stock ntfs3 actual warm median ms | best existing Road warm ms | stock / Road actual flush counts |
|---|---:|---:|---:|---:|
| g1 sparse | 64 | 85.45 | 125.27 | 65 / 66 |
| g1 dense | 64 | 94.93 | 136.25 | 65 / 66 |
| g4 sparse | 16 | 54.37 | 65.49 | 17 / 18 |
| g4 dense | 16 | 50.25 | 67.66 | 17 / 18 |

These comparator modes have different durability/recovery implementations;
they are not equivalent acknowledged guarantees. The new ring was not run
in them. If every checked dependency costs a physical flush, even unbounded
K gives at least 128 / 32 dependencies in these serial workloads, versus
65 / 17 actual stock flushes (and 66 / 18 prior Road). This remains before
real checkpoint, bootstrap, ordinary SI/FN/INDX, application DATA, transport
and mount costs. Thus ring amortization can approach two dependencies/txn,
but **does not establish stock-ntfs3 speed or eliminate the causal difference**.
If a future actual implementation reduces enough other cost, independent
overlapping fsync groups can share safe group phases, or a separately
qualified native/storage protocol changes the critical dependency, the
comparison could change. None of these is proven here. For a single
serialized fsync, a future request cannot be batched before it exists.
Do not optimize microseconds against this fundamental phase budget.

## 2. Reservation and protected evidence contract

Abstract checksum-valid canonical slots: ledger (generation/index, owner,
predecessor digest, home digest, decision ID); native-evidence (generation,
index, same predecessor/home/decision ID, exact expected ledger digest);
two distinct root copy identities (epoch, anchor, hold, dependency bank and
exact authority/native hashes); and two distinct checkpoint banks.
**None is a native NTFS disk format.** All bytes are standalone 4 KiB
arrays; SHA integrity assumes exclusive ownership and no adversarial
rewriting of complete media histories.

At restart, an independent native provider is an explicit prerequisite
(default refusal without it). The model simulates root/terminal validation
by parsing these abstract byte arrays, verifying both roots and their
referenced bank bytes, anchor/oldest generation, and contiguous generation
chain from the oldest held reference. Newer root cannot unilaterally
release older root's references. Unknown future/orphan record after a gap,
same-epoch mismatch, stale/foreign slot, wrong copy identity, corrupt
referenced dependency, wrong native decision link, overflow of monotone
u64 generation/epoch, missing or torn root, and unexplained HOME changes
refuse. No choosing max valid slot generation as commit proof.
Modulo index wraps, not generation. Both roots and all still named
dependencies must remain independently qualified.

Before each native phase, admission requires actual independently verified
stable head/home authority, both roots in the same checked epoch, opt-in
ownership/device/fault-unit prerequisites, and enough **both** ledger and
native capacity after preserving all root references and fixed checkpoint
reserve. Immutable reservation is bound to the exact observed snapshot;
a stale reservation or revoked exclusion refuses before writing. Produce
the transaction only for the reserved generation/index. Model locks
throughout this operation are assumed; no real write-exclusion primitive
has been demonstrated. A production certificate must prove actual
reservation across wrap/pin/allocation while writer ownership is held.

- Phase 1 uses only the reserved native evidence unit. Partial write before
  complete synthetic decision yields previous stable head (with independent
  provider prerequisite); no ACK.
- Phase 2 allowed only after exact completed native decision and checked
  tail receipt, writes only the reserved ledger slot + HOME. Incomplete
  successor is repairable *conditional on* #99 full-cohort authority proof
  and intact older generation. A torn/unwritten inactive slot conveys no
  authority. Recover exact pair before new admission. The home function
  is an opaque exact generation token, not actual recovery input;
  #99 supplies the separate real fixture conditional cohort derivation.
  Missing authority referenced by a root refuses; missing newest authority
  with independently qualified decision and surviving predecessor may be
  rebuilt, not silently ACKed. Unknown corruption refuses.
- ACK independent of byte equality, only exact current generation's native
  decision, ledger, HOME, stable roots and all receipts; bitmask bits 0–5
  model tail/home/authority/final fence/readback/DATA checked success, bit6
  error. Exactly 63 is the success combination. An interrupted or errored
  call can leave a complete recoverable decision without an ACK.

### Retirement and restart

When capacity is full, **separate checkpoint reserve remains free**.
Checkpoint plan derived from stable head, actual retained roots and chosen
held dependency (pin can prevent freeing all slots). Publish dependencies
in inactive bank with checked durability, root A with checked durability,
then B. Both dependencies and roots are bound to an exact independent
synthetic context certificate (which is an abstract stand-in for actual
native proof, not proposed log record fields). Current bank is never reused
while either retained root references it. No transaction admission during
mixed root epochs, even if space happens to remain. Recompute safe required
set every time from the two validated roots after checked completion.
There is no volatile “retired” flag or immediate old slot clearing. A later
reservation can overwrite an old physical slot only if it is absent from
both roots' protected generations. Stale bytes in unused slots are not
a current authority.

After interruption before root A advances, an unreferenced partial inactive
bank can be discarded/rebuilt with old heads retained. If A is wholly valid
new epoch and B wholly valid old epoch, with all dependencies verified,
model resume_b reconstructs the exact expected distinct B from actual
persisted A and its bank, without a previous volatile Checkpoint object.
It still requires independently checked A durability before B. Any torn
root or missing referenced bank/native certificate refuses and no evidence
is reclaimed; **refusal is not successful recovery**. A real native root
fallback and repair certificate is missing here. Even after both synthetic
roots equal expected new context, absent independent native provider token
means no admission or reuse.

## 3. Independent finite proof on abstract arrays

Python implementation uses canonical wire/checksum, explicit modulo
mapping, snapshot-bound reservation, actual array masks and dependency
checks. Independent oracle in verify.py forms explicit unions of each
root's required generation sets (not the model's min-floor scan), checks
selected slot indices, complete raw protected evidence preservation,
exact expected bytes, statuses and receipt/error combinations without
using implementation admission decisions as oracle.

Seven ring dimension combinations: 2/2, 4/4, 8/4, 4/8, 8/8, 16/8, 16/16.
Across long-run increasing generations: 221 acknowledged abstract
transactions, 48 checkpoint publications, 28 ledger / 31 native modulo
wraps, 892 explicit protected-generation preservation comparisons.
Each run exercises full stop, pin-retaining checkpoint, then root-certified
safe reclaim; smallest ring stays full when previous gen remains pinned.
Stale old roots after reused bank/slots, generation overflow, unqualified
pin, expired/stale reservation, missing external exclusion/certificate,
valid orphan beyond a gap, nonfull mixed epochs and wrong-order receipt
all refuse.

Three separate wrap/cut matrices (2/2, 8/4, 4/8) exercise ledger versus
native capacity bottlenecks. Per matrix:

| Stage | Mask outcomes |
|---|---|
| Native decision alone (256) | 192 exact-old/torn/no decision; 64 complete decision requiring repair |
| HOME × ledger (65,536) | 63,488 repair; 2,048 byte-identical complete NEW; no invalid ACK |
| Separate checkpoint bank pages (65,536) | all preserve active bank and old roots; full ring remains blocked |
| Root A (256) | 64 old; 64 valid mixed; 128 refuse (torn) |
| Root B after complete A (256) | 64 mixed; 64 both fully new; 128 refuse (torn) |

Mask values repeat when unchanged sectors have identical bytes. Recovery
and receipt checks deduplicate by exact bytes only and count mask
multiplicity independently. Each phase-2 mask × 128 receipt combinations
represents 8,388,608 logical combinations/matrix, with 4,096 unique raw-state
receipt executions per matrix, zero false ACK. All 64 mixed valid A states
per matrix independently reconstruct expected B from persistent array
context with no previous volatile plan, and require checked A receipt.
No reused evidence while either root still references it. Repeated repair
mask closure of each dimension is independently enumerated pairwise OR
(65,536 pairs); every distinct reachable repair state again produces exact
expected result. Torn-root outcomes intentionally refuse, not counted as
successful native recovery. See deterministic results.json.

## 4. Stop / remaining actual evidence

The architecture can be safe and capacity-bounded **if** independent actual
native checkpoint/restart certification, verified native-log space
reservation, exclusive writer lifecycle, exact durable cohort and
ledger ownership are available. These are currently missing for a runtime.
Native open-source log code and #97 live capture show the exact single
SI decision, not a new qualified multi-transaction producer through wrap,
checkpoint dependency allocation, actual root A/B retirement and resumption.
A genuine target-profile reference/model of that native lifecycle must
establish actual rooted LSN/transaction/dependency semantics and durable
order without inventing log opcodes or treating unknown bytes as storage.
Independently proving an opt-in allocated authority file does not prevent
Windows or other raw/VFS writers; native Windows cannot interpret the ledger
in dirty recovery. Hardware-specific durability and actual performance
require later authorized tests. Keep normal dirty refusal intact, and no
runtime path or main change. No physical device/desktop/VM involved.

## Reproduce

From repository root, Python 3 standard library only:

```sh
sh research/native-si-ledger-ring/run.sh
```

The runner compares independent calculations to deterministic proof and
budget JSON. No commands accessing any actual device or external sources.
