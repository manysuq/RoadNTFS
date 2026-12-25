# Bounded synchronous ordinary DATA group commit

Independent local experiment from verified `c395c27`; diagnostics
`f14ad48` show that the repeat 128 KiB overwrite spends 92–94% of
elapsed time inside the current private undo transaction, mostly its
necessary ordered old-log, PREPARED, target and CLEAN durable phases.
This is **not native NTFS $LogFile**, a production driver, or an attempt
to speed the benchmark by skipping fsync or changing crash semantics.

## Alternatives and choice

A single request must preserve the existing data-undo guarantee. Its
old picture must be durable before PREPARED; PREPARED must be durable
before any target mutation; targets must be durable before CLEAN; CLEAN
must be durable before reporting successful synchronous completion.
Combining old payload and PREPARED in one unordered flush could leave
a valid durable PREPARED header with an incomplete old payload. Redo
instead of undo changes the before-CLEAN failure/recovery decision.
FUA/preflush may combine commands but not the required ordering; device
emulation can still require the same barriers. None are adopted.

The more efficient **concurrent** journal model amortizes the same
durable phases over two independent pending synchronous writes. In
the bounded first prototype, both requests must be complete 4 KiB
aligned, adjacent, non-overlapping logical ranges of the **same already
existing ordinary nonresident file**, at most 64 KiB each, ≤128 KiB
total, same open file object, same live thread group, same credentials,
same supported synchronous flags and I/O priority. Only explicitly
O_DSYNC/O_SYNC style calls are considered. No append, growth, resident,
unlogged, overlapping, asynchronous, unaligned or unsupported group.
Use the existing checked KIND_DATA transaction for the concatenated
logical span. No new journal fields, kinds, versions or recovery
algorithm needed. This is a true group of two independent user calls,
not a replacement workload using one larger user pwrite.

Both caller threads wait until the **same durable CLEAN** publication.
The combined transaction has the same exact old/new payload and original
serial recovery semantics. If an attempted grouped transaction fails
before CLEAN, both uncompleted requests fail and prior recovery restores
the exact old two-range data; if CLEAN was durable, both target ranges
are durable. No successful call can be rolled back because another
group member failed later. Concurrent independently pending adjacent
requests may become jointly atomic (stronger, explicitly selected).
When not grouped, the original serial API and recovery behavior remains.

## Bounded coordinator and failure handling

Explicit independent mount modifier `experimental_group_commit`
requires the existing explicit journal and RW path. Never enable by
default. One mount-local pending slot, one pair at most. Each possible
member copies its own user input in its own calling context before
queueing. One potential leader sleeps at most one jiffy waiting for an
eligible peer (Arch HZ=1000); usual kernel scheduling may delay wake-up.
A matching follower joins under a small separate queue mutex and waits
for completion; no inode or mount transaction mutex held while joining
or waiting for peer. No cross-process or cross-open batching.
Incompatible/no-peer calls fall back to their own existing serial
implementation with the already-copied input. Extra grouping buffer is
bounded to 128 KiB. No persistent requests or background async worker.

The leader concatenates the two saved byte inputs in increasing logical
offset order, then invokes the original ordinary journal implementation
with a local synchronous kiocb. Under the original inode and mount
writer locks it must recheck current nonresident same-size range and
all original request/mapping/rlimit/cache invalidation guards. Shared
thread group ensures same process rlimit, same credentials and open FD.
If union preparation fails *before* attempting the journal, both
threads fall back separately in their own original contexts. Once
the journal is attempted, never retry the combined write; use the
original error latch/atomic rollback. Return exactly each individual
count and own resulting position on full combined success; otherwise
its own error, restoring each input iterator appropriately. Publish
peer result before completion and never retain stack pointers after
completion. The caller tasks remain alive throughout their synchronous
calls. Other requests may run serially before the pair acquires the
original locks; this is normal concurrent serialization, not a bypass
of shared writer locking.

## Modeled I/O cost, identical durability calls

For two concurrent independent adjacent 64 KiB data pwrite calls:

| | Two prior serial transactions | One group transaction |
|---|---:|---:|
| User pwrite calls (same size each) | 2 | 2 |
| Old payload + new target bytes | 256 KiB | 256 KiB |
| PREPARED/CLEAN header bytes | 16 KiB | 8 KiB |
| Completed data/header sectors (512 B) | 544 | 528 |
| Required internal ordered flushes | 8 | 4 |
| Explicit caller fsync/syncfs | unchanged | unchanged |
| Success condition | each durable CLEAN | both only after durable CLEAN |

A meaningful concurrency benefit is plausible because four fixed durable
phase flushes are removed **by forming one stronger atomic transaction**,
not by skipping any phase of a transaction. Single-request throughput
does not improve and waiting for a peer can increase single-call
latency. Benchmark equal actual two-thread requests and all caller
durability calls, include pair occurrence, wall time and per-request
latency, single/no-match controls, exact raw data/map/allocation and
native independent remount. Do not remove ungrouped samples based on
timing or pretend native NTFS journal semantics are identical.

All work private regular-file QEMU images only, no host module, real
user disk, system configuration or public branch. Original proven
modules and results are preserved.

## Implemented and verified bounded prototype

The C VFS coordinator implements the described one-slot short rendezvous,
two-member adjacency match, original copied-input ordinary write path,
and no-retry-after-journal-attempt rule. The original Rust journal code
and all on-disk fields are identical to the exact previous module.
Same inode and mount transaction locks are acquired in the old path;
no wait for a peer while holding those locks. A combined attempt refuses
resident/growth/range changes under the locks and hands a pre-transaction
failure back to both callers for their independent paths; the grouped
failure tests demonstrate no fallback on actual journal EIO. Queue data
are synchronous call-stack objects, protected by completion release and
acquire ordering. Mount option guard and unmount counters identify
actual group transactions; counters are not a correctness oracle by
themselves, so raw journal generations are independently verified.

There is one potential paired group in flight per mount; unrelated calls
go through the existing serial path. Matching additionally requires
one shared open file object, one thread group and credentials, identical
supported synchronous flags and I/O priority, and unambiguously
adjacent aligned ranges. The ordinary locked verification, per-process
size limit, page cache eviction and allocation/ownership checks all
remain. No support for group across distinct opens, arbitrary files,
nonadjacent ranges, appends or asynchronous calls is asserted. The
specific concurrent truncate/credential-change scheduling space was not
exhaustively tested; the runtime under-lock same-size guard is a
deliberate conservative fallback. No production-load or real-volume
claims.

### Verification

Fresh full checked-overflow standalone Rust suite: **121 passed, 0
failed, 2 previously ignored**. No Rust journal changes were necessary.
New ordinary QEMU tests, independently prepared stock native images:

- **10 actual failed 128 KiB combined transactions** on contiguous and
  32-run layouts: failed old payload/PREPARED/target/CLEAN writes, both
  original pwrite calls actually observed EIO, existing write latch
  engaged, and guest was abruptly powered off. The candidate reports
  the failed group (not independent fallback); actual raw pending
  header count/physical plan/old payload and checksums match the complete
  two-call combined span. The **exact previous c395c27 module** (not
  the new implementation) mounts the image through its unchanged
  serial journal recovery and restores every original nonjournal byte.
  An additional existing-style mixed-sector PREPARED history with
  interrupted original serial undo recovers exactly through that same
  previous module.
- **Two committed O_DSYNC power cuts**, contiguous/32-run: both original
  pwrite calls returned their full individual lengths; abrupt QEMU kill
  occurred immediately after acknowledgement, *without subsequent
  explicit fsync/syncfs or unmount*. Raw journal generation advances by
  precisely one transaction and is CLEAN, exact complete new bytes
  persisted. The exact previous module's serial mount retains the
  entire new picture and the stock native reader independently verifies
  it. No change to existing synchronous durability semantics.
- **56 actual synchronous pwrite calls**, normal queue stress across
  1/32-run images: 12 successive adjacent pairs and four simultaneous
  independent quarter writes each. Exactly 26 groups (52 requests)
  completed; four requests remained serial under the bounded single
  active-group slot. Every per-call return, explicit durability call,
  independent file position, final generation, exact raw file and
  native mapping/bitmap verified; no hangs or stale pending slot.
- Normal option guards leave full image SHA unchanged; unaligned RMW,
  EOF-adjacent and zero-byte operations fall back, preserve original
  untouched bytes and physical allocation, and complete through stock
  native independent verification.
- Full previous ordinary exact old-data read suite re-run with the new
  option disabled: 7 injected old read failures leave the complete
  raw image SHA unchanged, 4 post-read log/target failures roll back
  exactly, option and partial O_SYNC controls pass. This is the original
  serial implementation regression through the new wrapper with
  grouping off.

These are defined synthetic QEMU read/write failures and power cuts,
not guarantees against all real storage, Windows recovery behavior,
or arbitrary filesystem geometries. No change to native NTFS $LogFile;
the old module actually understands all new pending and committed
pictures because grouping uses only its existing KIND_DATA format.

## Final measured concurrency result

Six randomly ordered matched rounds, four physical layouts, all three
implementations, **72/72 independent sample checks PASS**. Prior exact
module f7b6ad67…, new be7182f2…, same Arch stock kernel 7.3.8-arch1-1,
QEMU TCG 2 vCPU/768 MiB cores 8–9, cache=none raw regular file, 512-byte
sectors. One independently prepared source per physical map, fresh
clone for each variant/sample. Two independent concurrent threads in
each sample pwrite 64 KiB adjacent ranges on the shared O_DSYNC FD,
each followed by its **own fsync and syncfs**. First pair and a repeat
warm pair timed separately. Pair wall measured from earliest caller
start to latest caller completion; per-caller latency separately.
Prior and current both use the previously verified explicit DATA target
and old capture grouping; new adds only adjacent synchronous group
commit. Native actual **kernel ntfs3**, not ntfs-3g. Complete exact data,
initialized/allocated size, physical runlist, native allocation bitmap,
original file position and stock native re-mount/ntfscat checked for each
sample. For Rust, compare the entire nonjournal raw image outside the
two target ranges as well as all target bytes, and exact independent
header generation advances. No posthoc sample filtering.
All **48/48** opportunities actually formed one transaction
(96 individual pwrite requests); observed generation and counters
confirm every pair. No missed pairing was removed.

| Physical runs | Phase | Prior median (range), ms | Group median (range), ms | Native ntfs3 median (range), ms | Group elapsed reduction; wins |
|---:|:---|---:|---:|---:|---:|
| 1 | First | 38.525 (35.616–41.891) | 29.822 (29.004–31.169) | 9.647 (9.010–10.945) | 22.59%; 6/6 |
| 1 | Repeat | 20.248 (19.492–20.994) | 11.927 (11.404–12.331) | 4.745 (3.794–5.718) | 41.10%; 6/6 |
| 4 | First | 39.578 (38.046–45.622) | 30.849 (29.314–31.478) | 10.510 (8.967–13.775) | 22.06%; 6/6 |
| 4 | Repeat | 20.741 (20.278–21.531) | 12.263 (12.003–12.621) | 4.794 (4.280–6.107) | 40.88%; 6/6 |
| 16 | First | 39.673 (38.517–41.873) | 31.166 (30.572–34.792) | 9.965 (9.396–11.352) | 21.44%; 6/6 |
| 16 | Repeat | 20.908 (20.254–22.073) | 12.256 (11.987–12.502) | 4.936 (4.502–5.218) | 41.38%; 6/6 |
| 32 | First | 41.060 (37.559–45.238) | 33.177 (31.804–34.546) | 10.648 (10.265–16.353) | 19.20%; 6/6 |
| 32 | Repeat | 20.385 (20.120–20.698) | 12.578 (12.358–12.990) | 5.416 (5.191–6.998) | 38.30%; 6/6 |

For each layout and both phases all six paired rounds favor true
group commit; all prior/new elapsed ranges do not overlap here.
Completed guest I/O requests / written 512-byte sectors / completed
flushes per pair in the two Rust modes (median counts, exact in
all samples):

| Physical runs | Prior | Group | Native typical |
|---:|---:|---:|---:|
| 1 | 18/544/10 | 10/528/6 | 10–11/272/6 |
| 4 | 20/544/10 | 13/528/6 | 12–13/272/6 |
| 16 | 32/544/10 | 25/528/6 | 24/272/6 |
| 32 | 48/544/10 | 41/528/6 | 40/272/6 |

Predicted 544→528 sectors and 10→6 completed flushes observed exactly.
The two callers' own fsync/syncfs remain unchanged. Each prior independent
journal transaction had four internal durable barriers; the single
stronger combined transaction still has all four. Old/new data bytes are
the same, the reduction is one redundant pair of headers and
amortization of one transaction's fixed ordered phases. Native still
has markedly lower wall time and does not implement this identical
private data-undo guarantee. No universal driver superiority claim.

Pair wall/tail latency improves, **not every individual call**. For
repeat warm, median faster/slower individual pwrite caller (before
explicit fsync/syncfs) is respectively:

| Runs | Prior faster / slower ms | Group faster / slower ms |
|---:|---:|---:|
| 1 | 9.914 / 19.552 | 10.932 / 11.055 |
| 4 | 10.212 / 20.308 | 11.172 / 11.240 |
| 16 | 10.208 / 20.368 | 11.215 / 11.309 |
| 32 | 9.979 / 19.408 | 11.666 / 11.688 |

Thus the earlier prior caller may wait longer for joint completion,
while the slow caller and completion of both improve considerably.
The initial 6-sample smoke comparison and the independent O_SYNC
(real two callers, 4/4 verified samples, 4/4 group opportunities)
are retained separately, not folded into the final statistics.

### Negative and no-match controls

Twenty-four independent two-round matched samples of singular O_DSYNC
64 KiB write, nonadjacent same-open concurrent dual writes, and
adjacent independent different-open calls on 1/32-run maps: **all
24/24 exact PASS, zero group transactions in every control**.
Identical original journal generation counts and relevant I/O counts.
The eligible single-caller pays the one-jiffy wait and extra copy:

| Runs | Phase | Prior ms | Opt-in group ms |
|---:|---|---:|---:|
| 1 | First | 24.495 | 26.777 |
| 1 | Repeat | 9.948 | 11.403 |
| 32 | First | 25.158 | 27.270 |
| 32 | Repeat | 10.167 | 12.009 |

A repeat single caller is ~14.6–18.1% slower in these controls.
Nonadjacent/different-open calls have unchanged original sectors/flush
counts and variable timings: no speedup is asserted. The feature
remains **explicit opt-in for the specific compatible concurrent
workload**, not a general single-write latency improvement, not default.
Further extension across nonadjacent ranges or different files would
require a separately designed and verified multi-owner recovery protocol
and locking, not implemented here.

## Reproduction / artifacts

```sh
RNTFS_CPUSET=8-9 taskset -c 8-9 python3 -u scripts/group-commit-fault-test.py
RNTFS_CPUSET=8-9 taskset -c 8-9 python3 -u scripts/group-commit-bench.py \
  --rounds 6 --layouts 1 4 16 32 --variants prior grouped native --workloads pair \
  --baseline-sha f7b6ad6776f1d78a6ad1479c192f044bbd23cfddbeb9345d8cd3642b7acc0a84
```

`results/group-commit-compare.{csv,txt}` (final 72), corresponding
`group-commit-smoke`, `group-commit-sync` and `group-commit-controls`
separate results; `group-commit-model-tests.txt`,
`group-commit-fault-checks.txt`, `group-commit-prior-regression.txt`.
Ready exact prior/current modules and model executable preserved at
`tmp/group-commit-baseline.ko`, `tmp/group-commit-verified.ko`,
`tmp/group-commit-models`; SHA-256 manifest
`results/group-commit-local-binaries.sha256`. Full original guest logs
in local tmp. Only private regular-file QEMU images with at least
10 GiB storage reserve. Do not mount this prototype on real volumes.
