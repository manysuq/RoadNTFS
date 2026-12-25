# Adaptive adjacent synchronous DATA group commit

Independent local experiment from verified static bounded group commit
`0ddf2bd`. That mode amortizes the same four durable private undo phases
over two compatible concurrent writes and measurably reduces paired
wall time, but the explicit one-jiffy rendezvous and duplicated copied
input cost ~15–18% on single 64 KiB calls. Keep the existing default and
static option semantics; the new independent explicit adaptive option
aims to avoid the cold singleton wait.

## Bounded adaptive policy (not a correctness decision)

A cold eligible ordinary synchronous call registers one immutable
short-lived **probe descriptor** under the existing small mount group
mutex, then invokes the original serial writer directly with its original
iterator. No extra user input copy and no rendezvous wait. A second
*actually outstanding* adjacent, compatible request (same file object,
thread group, credentials, flags, priority and aligned ranges) detects
the live descriptor. It too takes the original path, because the first
may already have begun its transaction. The detection teaches a bounded
hint for a subsequent burst, not a retroactive grouping decision.
Incompatible requests do not teach one.

The hint contains only ordinary inode number/sequence, process TGID,
flags/priority and scalar expiry/budget; no retained file reference,
credential pointer, task pointer or persistent proof. At most two calls
receive a hint credit, expiring 100 ms after learning/actual successful
group. A compatible arrival to an already pending group may join by the
original checks. Only the same original bounded one-jiffy rendezvous
can be used on hinted calls. A successful actual group refreshes the
two-credit short hint. An unsuccessful/no-peer burst consumes credit;
cold work returns to the direct path. The probe is a live synchronous
call-stack descriptor removed under the queue mutex before that call
returns. No queue mutex is held during the original serial write or
transaction lock acquisition. The hint affects scheduling only: all
actual group eligibility, same-file/credentials/adjacency checks,
same-size check under original inode and mount writer locks, actual
physical plan/ownership validation, existing error latch and journal
durability/undo are unchanged. No early successful completion.

The cold first pair may be serial; sustained compatible concurrency
can learn and group subsequent pairs. Static explicit grouping remains
useful for known concurrent requests where a caller accepts the
rendezvous on the first pair; adaptive for mixed traffic where
cold single write latency matters. Some calls immediately after a
learned burst can still wait; strict finite credit/expiry prevents
indefinite guessing. This is not a general predictor or guaranteed
pair formation.

## Avoid duplicated kernel input copy

The original internal writer still copies the user iterator exactly as
before on ordinary/default and cold adaptive direct paths. The old
static group wrapper captured each caller's user bytes, then copied its
own already captured kernel buffer again via a kvec iterator inside the
original writer. A bounded internal borrowed-capture argument removes
only that redundant kernel copy: the original checked writer consumes
the fixed already-captured kernel bytes, without owning/freeing them,
and the outer wrapper owns each original iterator's bookkeeping and
buffer lifetime through completion. Same count, flags, locks, preflight,
new-block RMW, commit, and user return. No raw user pointer or asynchronous
buffer retention. No new disk format or durability changes.

## Honest measurement

Exact original ungrouped c395c27, exact previous static 0ddf2bd, and
the explicit adaptive candidate on the same pair-first/repeat and
single/nonadjacent/different-open ordinary workloads. Do not remove
cold fallback or missed groups, and verify exact actual generation and
data/maps for every sample. Measure adaptive first and repeat separately,
because first misses are intentional learning and should not be hidden.
Bounded group eligibility/learn counters plus raw on-disk transaction
counts are reported. Actual ordinary adaptive stress and crash tests
must demonstrate same old/new recovery through exact prior module,
not change any barriers or protocol. Only private regular-file QEMU
images, ready binary snapshots preserved, no user disk/host/main changes.

## Implemented and verified

In the candidate the new adaptive modifier is independent of, and
mutually exclusive with, the original explicit static modifier. Both
require the original explicit journal/RW path. Default and static
rendezvous policy are unchanged. Mount-local counters expose actual
learns/direct/hint decisions, but every real grouped transaction is
also checked independently by raw journal generation and exact data.
Neither the scalar hint nor the live probe is an ownership proof.
During a cold direct call its stack probe is removed under the mutex
before returning, even on an ordinary failure. Group matching still
uses the complete live request's exact open file/thread group/credentials,
flags, priority, adjacent range and original inode/mount writer checks.
No potentially changed user pointer is reused: only an already copied
kernel-owned buffer is borrowed through the original write helper,
with the wrapper owning the original iterator accounting. Default
unborrowed input owns and frees its allocation as before. No new Rust
journal kind/version/format and no altered recovery algorithm.

Fresh full checked-overflow standalone Rust suite: **121 passed, 0
failed, 2 previously ignored**. Actual normal adaptive QEMU fault/queue
suite completed:

- Option/valued-flag/RO/unlogged/mutual-exclusion guards leave exact
  full-image SHA unchanged.
- 28 actual synchronous pwrite calls on each of 1/32-run layouts
  (successive adjacent pairs followed by four concurrent callers):
  12 actual groups per layout, exact independent file data, physical
  map, bitmap and header-generation count. Cold learning and genuine
  warm groups, no hang/dangling queue.
- Normal burst controls on both layouts: two cold learning pairs,
  two subsequent actual groups; exactly two singleton rendezvous waits
  under finite credit, then direct calls (six direct calls overall),
  and another direct call after a 150 ms hint-expiry delay. All
  twelve writes per burst have exact raw/native data and generation;
  no false pairing.
- Two actual learned-group **O_DSYNC success cuts** (1/32) after cold
  priming with same old bytes: both callers return their requested
  counts, immediately cut the QEMU without subsequent explicit
  fsync/syncfs or unmount. The exact old original c395c27 module intact
  performs its normal serial journal mount, retains the complete new
  durable image, generation and CLEAN; stock native independent check.
- Actual learned group **old-data READ EIO before PREPARED** on 32-run
  target, after two normal cold same-data writes. Both callers observe
  EIO and existing latch, kernel report of actual 128 KiB combined
  attempt. Independently recreate cold priming with the exact previous
  serial module; failure leaves the same CLEAN generation, whole
  normalized data and allocation unchanged. Original serial recovery
  leaves even the actual failed image's full SHA unchanged.
- Entire earlier static-group correctness suite **re-run on the new
  borrowed-input implementation**: ten actual grouped failed
  old-log/PREPARED/target/CLEAN writes, two successful O_DSYNC cuts,
  repeated recovery of mixed sectors, ordinary option/partial/stress
  cases all PASS. The same exact prior module recovers every actual
  pending group/retains committed groups. One earlier static test
  rendezvous missed (valid original single transaction instead of
  combined). Preserved its pending count16 offset0 len65536 header,
  checked old payload and exact affected bytes, normal guest reboot,
  old-module original serial correction exact. The earlier setup
  miss is not counted as a real grouped power cut. A fresh complete
  grouped suite passed; no timing samples were filtered.
- An initial adaptive test expected post-PREPARED sector write
  failure after prior priming, but the QEMU filter instead injected a
  real READ failure (kernel READ event) and retained CLEAN. The
  harness's expected pending assertion failed, not the recovery proof.
  Original attempt logs retained. The final explicit read-EIO
  case removes preliminary whole-file pre-read so the actual selected
  old data capture fails; the separate full static combined failures
  cover post-PREPARED without that ambiguous expectation.

No native NTFS $LogFile or Windows recovery compatibility is claimed.
Normal synthetic crash-consistency coverage, not arbitrary geometry,
all possible kernel scheduling or real storage guarantees.

## Matched performance

Main complete six-round randomized matrix: **96/96 exact independent
samples PASS**, 1/32 physical-run extremes, two workloads and four
implementations. Exact original ungrouped module f7b6ad67…, exact
previous static be7182f2…, new 7eb04f2a… in static/adaptive modes.
The original/static/modern modes all use both prior explicit DATA
read/write grouping flags. Same native-prepared initialized
128 KiB map cloned freshly, ordinary O_DSYNC pwrite per caller and its
own fsync/syncfs, first and repeat warm measured separately. Each
completed sample has prior/native stock remount, independent raw
logical/initialized/allocated size, physical runlist, native bitmap,
target payload and original other nonjournal bytes validated. Exact
raw journal transaction count and actual per-call/group counters.
No other intentional local heavy task ran during timed comparisons,
all timing samples included.

Elapsed medians (range) ms:

| Physical runs | Work | Phase | Original ungrouped | Previous static | New static (borrow input) | Adaptive |
|---:|:---|:---|---:|---:|---:|---:|
| 1 | Adjacent pair | First | 37.869 (36.334–42.885) | 30.878 (28.891–43.683) | 29.617 (28.328–32.667) | 39.757 (36.739–41.085) |
| 1 | Adjacent pair | Repeat | 20.180 (19.880–21.295) | 12.184 (11.513–12.675) | 12.022 (11.310–12.744) | 12.355 (12.122–12.902) |
| 1 | Single 64 KiB | First | 24.668 (23.886–25.334) | 26.148 (25.589–27.185) | 26.921 (25.885–33.434) | 24.605 (23.907–25.677) |
| 1 | Single 64 KiB | Repeat | 9.906 (9.763–10.061) | 11.198 (10.866–11.887) | 11.371 (10.831–11.760) | 9.839 (9.639–10.158) |
| 32 | Adjacent pair | First | 41.122 (38.706–42.957) | 33.226 (32.393–38.503) | 32.906 (30.993–33.509) | 41.234 (38.614–42.212) |
| 32 | Adjacent pair | Repeat | 20.687 (20.267–21.171) | 12.951 (12.599–13.617) | 12.641 (12.203–12.762) | 14.151 (13.799–14.396) |
| 32 | Single 64 KiB | First | 25.457 (24.790–26.175) | 27.801 (26.459–28.656) | 27.457 (27.036–29.197) | 25.923 (25.592–27.094) |
| 32 | Single 64 KiB | Repeat | 10.266 (9.933–10.601) | 11.583 (11.226–11.968) | 11.810 (11.080–11.913) | 10.421 (9.856–10.593) |

Cold singleton adaptive path entirely skips explicit rendezvous:
all 12 singleton samples had two direct calls, zero learn/hint/wait
or group. Warm single latency vs previous static is 12.1% lower
on one run and 10.0% lower on 32 runs, near the original ungrouped
latency (0.7% lower/1.5% higher; within variability). User still
performs exactly the original durability calls; solo writes keep
272 sectors/5 flushes. We do **not** claim improvement over the
old ungrouped driver for cold single writes.

Adaptive cold first pairs are deliberately original serial (12/12).
All **12/12 warm adjacent pairs really grouped** after learning (24
individual calls). Prior static achieved 23/24 total groups; one
cold pair missed rendezvous, retained. New static achieved 24/24.
Actual group uses same 528 sectors/6 completed flushes; serial pair
544 sectors/10 flushes; identical per-caller durability calls.
Adaptive repeat paired wall improves 38.8% / 31.6% vs original
ungrouped, but on 32 runs is slower than the previous static warm
paired median. Static mode benefits the first compatible pair,
adaptive first pair does not; explicit policy choice, **not an
unconditional latency improvement**. Borrowing already-captured kernel
input removes a structural double copy, but static elapsed benefit
is not consistently established by these samples. Do not claim a
performance gain for that isolated change. Initial 16-sample smoke
is separate (including a 133 ms staticnew outlier) and not blended
into the final matrix.

Additional **36/36 exact three-round matched controls** (nonadjacent
same-open and adjacent different-open on both layouts):
all 12 adaptive samples had four direct calls, zero learns, hints,
wait-for-peer solo counters or groups. Same exact native mapping,
original transaction generations and I/O counts. Warm elapsed
medians ms:

| Runs | Work | Original | Previous static | Adaptive |
|---:|:---|---:|---:|---:|
| 1 | Nonadjacent | 18.830 | 19.017 | 19.099 |
| 1 | Different open FD | 20.250 | 20.309 | 20.025 |
| 32 | Nonadjacent | 19.310 | 19.102 | 19.353 |
| 32 | Different open FD | 20.747 | 21.255 | 20.617 |

No universal speed claim for incompatible concurrency. No new matched
native speed comparison is made in this adaptive experiment; the
preceding [72-sample static group study](GROUP_COMMIT_DESIGN.md) already
showed actual kernel ntfs3 much faster at the same two-call workload.
Choose original for conservative default, explicit static for known
closely coupled adjacent concurrent writers, and adaptive as a limited
opt-in policy for mostly solitary/incompatible traffic with short bursts
of compatible concurrent writes. The hint is not suitable for every
workload and no default is enabled.

## Reproduction / artifacts

```sh
RNTFS_CPUSET=8-9 taskset -c 8-9 python3 -u scripts/adaptive-group-fault-test.py
RNTFS_CPUSET=8-9 taskset -c 8-9 python3 -u scripts/group-commit-fault-test.py
RNTFS_CPUSET=8-9 taskset -c 8-9 python3 -u scripts/group-commit-bench.py \
  --rounds 6 --layouts 1 32 --variants prior staticprior staticnew adaptive \
  --workloads pair solo \
  --baseline-sha f7b6ad6776f1d78a6ad1479c192f044bbd23cfddbeb9345d8cd3642b7acc0a84 \
  --static-baseline-sha be7182f20a734cde148acb733851c01607e1296c407162825333de6620843d09 \
  --output adaptive-group-compare.csv
RNTFS_CPUSET=8-9 taskset -c 8-9 python3 -u scripts/group-commit-bench.py \
  --rounds 3 --layouts 1 32 --variants prior staticprior adaptive \
  --workloads nonadj different \
  --baseline-sha f7b6ad6776f1d78a6ad1479c192f044bbd23cfddbeb9345d8cd3642b7acc0a84 \
  --static-baseline-sha be7182f20a734cde148acb733851c01607e1296c407162825333de6620843d09 \
  --output adaptive-group-controls.csv
```

All prior/current exact modules and test binary kept at
`tmp/group-commit-baseline.ko`, `tmp/static-group-baseline.ko`,
`tmp/adaptive-group-verified.ko`, `tmp/adaptive-group-models`;
manifest `results/adaptive-group-local-binaries.sha256`. Main and
additional controls `results/adaptive-group-compare.{csv,txt}` and
`results/adaptive-group-controls.{csv,txt}`. Preliminary smoke results,
full model, adaptive fault, static regression, missed pair fallback
recovery and initial setup expectation record also retained; full logs
and preserved failed test fixtures in local tmp. Only private
regular-file QEMU images, no user disk/host/main/public changes and
at least 10 GiB disk reserve. No real-volume mount recommendation.
