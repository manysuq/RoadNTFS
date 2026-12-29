# Typed native metadata transaction owner (ordinary research)

[Design and invariants](DESIGN.md). Stacks on #91, with an explicit module
opt-in `ordinary_native_meta_txn=1` for the same compiled/scatter/wave
ordinary fixture. This is native metadata ownership/transaction refactoring,
not a different DATA implementation, writable-admission widening, a new
persistent journal, or recovery. Actual old/new comparisons, required guard
set+fence, ordinary scope/census, DATA completion, metadata completion+fence,
actual postimage, errseq and dirty refusal remain checked as before. Same
full-image independent test oracle and stock read-only re-open.

## Implementation

`guard_patch.rs` compiles the dirty/clean guard successor from the admitted
raw immutable spans and exact USA schema; `txn.rs` binds four native object
roles into a single Rust owner with explicit lifecycle and exact before/after
pair. `txn_ffi.rs` exposes only mount-private lifecycle and const views. The
old C transport checks the same actual native pages against the owner-held
before pair and keeps all previous checks; before applying it also compares
the transaction predecessor to the current private cohort. Only the typed
owner can advance the two expected-cohort pages, after the unchanged
successful physical checks. Its commit checks both exact captured old pages
and both disjoint coordinates before modifying either. Failure poisons the
state and clears the view, preserving the previous mount failure latch. The
old full decoded candidate now shadows each phase, including both guards.

The nonshadow path no longer keeps separate legacy candidate/future,
locator, raw FILE stamp, compiled INDX stamp, bound/stamp and mutable C pair
allocations in the live mount. The single owner includes exact pending *old*
and *new* pages, so its retained storage is measured honestly:

| Retained metadata proof/transaction workspaces | Old | Typed |
|---|---:|---:|
| Nonshadow | 44,840 B | 17,688 B |
| Full independent shadow | 53,064 B | 54,800 B |

61% less requested retained metadata-workspace memory for the nonshadow
configuration (60.55% precisely). This count intentionally excludes the
unchanged private full wire cohort, native full plan, ordinary scope,
projection map, block I/O/cache buffers, allocator overhead and shared
mount state; not a claim about total memory. Peak mount allocation can be
different: the typed proof still uses temporary selected locator and exact
bind work before freeing them. Shadow keeps old full candidate/future
workspaces for independent proof, so it actually uses 1,736 B more.
No claim of a speed increase follows from this alone.

## Reproduction

Same existing guest toolchain (Rust 1.100.1, Arch 7.3.8-arch1-1,
QEMU TCG, matching stock ntfs3), plain disposable regular images only,
repository `RK_SWAP_*` environment and `POOL_TIMING_LOCK`. Generate in a
fresh OUT outside tree, never build/load on a user disk or on the host kernel:

```sh
python3 -B research/standard-native-meta-txn/stage.py --out "$OUT" > manifest.json
make -C "$RK_SWAP_MODULES/build" M="$OUT" RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" -j2 modules
w=research/standard-direct-writer/test.py
old=ordinary-scatter-compiled-wave
new=ordinary-scatter-compiled-wave-typed
python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes "$old" "$new" --calls 8 --fsync-every 4 --scatter-workload --trace-budget --output trace-g4.json
python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes "$new-shadow" --calls 1 --second-session --output shadow-second.json
python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes "$new-shadow" --calls 8 --cache-stress --output cache-stress.json
for group in 1 4; do
  python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes "$new-shadow" --calls 64 --fsync-every "$group" --scatter-workload --output "shadow-g$group.json"
  python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes "$old" "$new" ntfs3 --calls 64 --fsync-every "$group" --scatter-workload --trials 3 --output "matrix-g$group.json"
  python3 -B research/standard-native-meta-txn/report.py "matrix-g$group.json" --group "$group"
done
python3 -B research/standard-scatter-epochs/fault.py --module "$OUT/rust_ntfs.ko" --compiled-wave --typed-meta --density sparse dense --faults file indx flush --output errors-typed.json
python3 -B research/standard-scatter-epochs/fault.py --module "$OUT/rust_ntfs.ko" --compiled-wave --density sparse dense --faults file indx flush --output errors-old.json
python3 -B research/standard-native-meta-txn/guard_fault.py --module "$OUT/rust_ntfs.ko" --output guard-errors.json
```

First verified on the final module: 13/13 pure Rust tests (old full checks,
compiled guard equality with decoded reseal across every existing mutant
and tag-wrap cases, legal phase/terminal state checks, no partial expected
cohort publication when either predecessor/coordinate diverges). Existing
traced two-mode group-of-four workload on both namespaces passed 4/4 arms:
full independent raw equality, clean re-read, both native dirty guard blocks
completed and fenced before DATA, all DATA completed before both metadata
requests, shared checked flush completed before ACK. Exact permitted sectors
were identical between old and typed path, every new metadata transaction
committed once (4 including open/close in each 8-write/two-fsync run).
No replacement of the actual I/O path. Results in `results/trace-g4.json`.

Two-session full independent shadow and cache-eviction full shadow each
passed both namespaces. Every guard and timestamp pair matched the old
independent decoded producer exactly before I/O, full raw model checked
USA progression across changed clean sessions, native read-only reopens
verified, and the original pin stayed usable. Cache eviction between
fsync calls exercised the same exact live-byte read path: typed owner
retains no folio/BH pointers. See `results/shadow-second.json` and
`results/cache-stress.json`. Longer timing/phase-fault matrices are
separate evidence, not inferred from these proof runs.

## Long old-producer shadow and native guard qualification

Final module: `fb801b2ee85bdbf08d8df86dd11ef25e01ab5fff11fe2f109324a69a371c8972` (SHA-256,
also recorded per verified row). Across two namespaces:

| Proof workload | Arms | Exact old full-producer shadow transitions |
|---|---:|---:|
| 64 writes, one fsync each | 2 | 132 (66/session each) |
| 64 scattered writes, fsync per 4 | 2 | 36 (18/session each) |
| 8 writes with a cache eviction after each fsync | 2 | 20 (10/session each) |
| Two distinct changed clean sessions, 1 write each | 2 | 12 (3/session × four sessions) |
| **Total** | **8** | **200** |

Every typed predecessor/successor role was bound and every proposed complete
pair (DIRTY, TIMES, CLEAN) matched the old independent decoded producer and
physical+wire coordinates before IO. Each successful transaction committed
exactly once; no poison/aborts, no re-opening a pending view. Whole raw
expected image, untouched native log, independent native read and original
pin re-open all passed. In no shadow or normal case is this a dirty re-open
recovery test. [Single-fsync full shadow](results/shadow-g1.json) ·
[grouped full shadow](results/shadow-g4.json).

The 12 paired FILE/INDX/final shared-flush EIO arms also passed, across both
namespaces in both old and typed paths. Each initial guard was checked and
durable, failed TIMES epoch was never acknowledged, first/repeated fsync and
next write failed EIO(5), ordinary dirty reopen refused EUCLEAN(117), and
the entire independently allowed raw postimage matched. Typed state had
`prepares=2, commits=1, aborts=1, state=Poisoned`; only the opening guard
could advance expected state. No fallback to old metadata transport for
these cases. See [typed faults](results/errors-typed.json) and
[old controls](results/errors-old.json).

Separate **16/16** new paired native guard EIO arms used an actual generated
regular-file QEMU blkdebug failure on the old and typed paths at the same
phase, not a mock state transition. All complete raw images validated. The
following outcomes occurred in both namespaces and both modes:

| Injection | Previously acknowledged writes | Actual guard pair after orderly VM finish | Next ordinary mount |
|---|---:|---|---|
| Opening mirror write | 0 | Dirty primary, original clean mirror | Refused EUCLEAN |
| Opening checked flush | 0 | Both dirty | Refused EUCLEAN |
| Closing mirror write | 1 | Clean primary, dirty mirror | Refused EUCLEAN |
| Closing checked flush | 1 | Both clean | Clean mount succeeded |

The typed opening-error transaction was prepared but never published
(`1/0/1`, prepares/commits/aborts). The typed closing-error transition
also poisoned (`3/2/1`): only the opening guard and successful earlier
TIMES epoch committed, never the closing guard after its EIO. All cases
log checked shutdown failure. After the failed **closing** flush, prior
DATA/metadata had already completed and been acknowledged by their earlier
successful fsync; no new fsync was acknowledged during closure. Both newly
clean guard bytes were observed after orderly QEMU shutdown, so the clean
reopen succeeded (as in old control). This is not a dirty re-open or proof
that an erroring flush survives abrupt power loss. A mirror mismatch is
not a clean image and still refuses. No guard flag is reset on remount.
[Full exact guard error evidence](results/guard-errors.json).

The existing ordinary DATA-completion failure fixture was also run unchanged
for both old and typed metadata modes (first/last failed member, both
namespaces). All 8/8 arms reproduced the original ordinary error behavior,
exact independent allowed raw bytes, no FILE or INDX submission, zero
acknowledged batches, first/repeated fsync and next write EIO, dirty refuse.
The typed pending metadata view is now explicitly poisoned on that old
completion failure (`prepares=2, commits=1, aborts=1, state=Poisoned`). This
is testing metadata ownership cleanup, not a new/improved DATA transport.
[Typed error results](results/errors-data-typed.json) · [old controls](results/errors-data-old.json).

The extra matched trace of eight writes each with its own fsync also passed
both namespaces and both old/typed modes. Across all eight trace arms,
these were **the same exact permitted physical write sector sets and flush
counts**: group-four 320 sectors and 4 flushes, single-fsync 416 sectors
and 10 flushes (including open/close guards). Neither trace overflowed.
All 20 TIMES epochs in the typed arms and their 20 old controls had both
metadata requests in flight before either completed, DATA fully completed
first and the checked last flush completed before each user ACK. No
metadata transport fallbacks in the proof arms. The existing transport and
order are not changed by the new typed candidate owner.
[Single-fsync trace](results/trace-g1.json) · [intervals](results/trace-g1-summary.json)

[Grouped trace](results/trace-g4.json) · [intervals](results/trace-g4-summary.json)

## Matched performance: every write individually fsync'd

Three counterbalanced trials per (namespace, old/typed/stock), same module
for the two Road modes, same executable and seed, 64 scatter overwrites of
16 KiB (1 MiB) and 64 fsyncs. All 18/18 arms verified; no timings omitted.
Medians, ms (warm includes drain):

| Fixture | Old Road warm | Typed warm | ntfs3 warm | Old → typed steady median fsync* |
|---|---:|---:|---:|---:|
| Sparse | 143.82 | 155.18 | 116.08 | 1.373 → 1.521 |
| Dense | 134.62 | 140.99 | 104.29 | 1.281 → 1.311 |

* Median of each run's fsync after the first, then median of runs. Typed/old
paired warm ratios: sparse **1.210, 1.005, 1.079**, dense **1.047, 1.985,
0.954**. The dense trial 2 outlier is retained: unchanged DATA-call elapsed
was 51.05 ms instead of old 25.53, and checked TIMES flush 50.26 instead of
18.70 ms. Same 3104 written sectors / 66 checked flushes on both Road arms
in each successful run. No new transport makes those differences a proven
algorithmic regression; no stable warm speed gain is established either.

| Named Road elapsed phase (median ms, 64 fsyncs) | Sparse old → typed | Dense old → typed |
|---|---:|---:|
| Both guard preparations | 1.407 → 0.709 | 1.272 → 0.557 |
| Recurring TIMES preparation | 4.468 → 5.981 | 4.454 → 7.056 |
| All preparations | 5.929 → 7.488 | 5.726 → 8.013 |
| Verified ordinary scope | 11.46 → 12.11 | 11.35 → 12.01 |
| Existing checked DATA call | 29.89 → 32.33 | 27.13 → 32.67 |
| TIMES actual application | 49.51 → 53.23 | 48.09 → 46.58 |
| Proof binding (old sum or single typed call) | 3.94 → 3.92 | 3.95 → 4.06 |

The compiled guard removes the full-snapshot guard producer and did reduce
this named preparation phase. The new exact predecessor snapshot and typed
publication introduce explicit bounded copying/state checks: repeated TIMES
preparation is not cheaper at this stage. Cold mount was slower in these
paired observations, but the **unchanged full capture before typed binding**
also took median 67.79→173.01 ms (sparse), 204.80→332.75 ms (dense) despite
identical actual read sectors (4856/7312) and comparable binding time. Do not
attribute virtual host variability in this phase to a different admission or
claim a speed benefit from the smaller retained mount workspace. Retain the
architecture as opt-in research, not a promoted speed default.

[Raw matrix](results/matrix-g1.json) · [Paired phase/space summary](results/matrix-g1-summary.json)

## Matched performance: fsync after four writes

Another complete 18/18 counterbalanced arms, same 64 writes/1 MiB per run,
16 fsyncs instead of 64. Medians in milliseconds:

| Fixture | Old Road warm | Typed warm | ntfs3 warm | Old → typed steady median fsync |
|---|---:|---:|---:|---:|
| Sparse | 60.18 | 65.46 | 52.91 | 1.466 → 1.659 |
| Dense | 69.49 | 77.78 | 50.39 | 1.546 → 1.643 |

Typed/old paired warm ratios: sparse **0.749, 1.108, 1.101**, dense
**1.034, 1.134, 0.989**. The first sparse pair did favor typed, but the
other two did not; cannot select only that observation. Both Road modes
completed exactly 16 epochs, 2336 written sectors/18 checked flushes
including native opening/closing guard. No metadata wave fallback.

| Named Road elapsed phase (median ms, 16 fsyncs) | Sparse old → typed | Dense old → typed |
|---|---:|---:|
| Both guard preparations | 1.212 → 0.650 | 1.372 → 0.554 |
| Recurring TIMES preparation | 2.131 → 2.951 | 2.262 → 2.270 |
| All preparations | 3.343 → 3.600 | 3.555 → 2.883 |
| Verified ordinary scope | 3.093 → 3.312 | 3.620 → 3.409 |
| Existing checked DATA call | 12.10 → 11.59 | 12.00 → 12.95 |
| TIMES actual application | 11.25 → 12.38 | 13.28 → 12.73 |
| Proof binding (old sum or single typed call) | 4.113 → 3.710 | 3.989 → 3.870 |

Again, full capture before binding was slower in the typed arms despite the
same admitted native reads (66.47→160.51 ms sparse; 172.99→330.13 dense).
The first changed operation after that phase is typed binding; that binding
itself is not slower on these medians. The reason for the earlier capture
wall-time difference is not established (allocation layout and virtual
host variability can affect it); do not infer a read-path regression or
speedup from this experiment. No reads were removed.

[Raw matrix](results/matrix-g4.json) · [Paired phase/space summary](results/matrix-g4-summary.json)

## Decision and next safe architectural step

This minimum unified owner is functional, materially simpler in ownership and
lifetime, and reduces its retained metadata-proof/workspace allocations from
44,840 to 17,688 bytes. Its explicit predecessor/successor transaction state
allows the same terminal error latch at opening, timestamp publication and
closing, against a complete independent old-producer shadow. The raw guard
preparation is faster in all four per-fixture/workload medians. **End-to-end
write/flush speed is not an improvement:** typed was faster in only 3 of 12
paired warm observations; all such comparisons had the old/typed exact
sector/flush count, and all 12 paired typed-vs-stock observations favored
stock. The 60.55% figure refers to named retained workspace bytes, not
throughput. Leave the existing ordinary path as the selected speed control;
keep this implementation separate and opt-in. No promises on media beyond
the tested synthetic fixtures.

A next concrete design is a **single owned expected native cohort**: move
the stable current wire allocation into the metadata lifecycle owner so C
only has a strictly read-only view after initial capture. With no competing
mutable expected-cohort pointer, a pending transaction could borrow the
exact immutable two predecessor pages from that owned allocation through a
checked serialized lease, rather than holding an extra 8-KiB copy and then
comparing that copy to the cohort before/after. The lease must prohibit any
other mutation, invalidate on every failure, and end before owner publication;
only actual physical pre/post comparisons and the checked completion/fence
and errseq path authorize returning to ready state. Keep the present
before-copy implementation and independent full current/raw oracle as shadow
until equivalence on invalid predecessors, cache eviction, lifetime and
actual failure cases is established. Do not waive bytes using a generation
or cache-hit assertion. This removes a newly explicit structural duplicate
only if the ownership/lifetime proof is real; it is not permission to change
I/O ordering or reduce the currently required read set. Native namespace and
allocation transitions/general writable admission remain future milestones.

Final verification of this stage on the single final tested module: **36/36**
matched timing arms, **8/8** matched trace arms, **200/200** exact old-full
producer shadow transitions (including two-session/cache-eviction proofs),
**36/36** real virtual error arms across old/typed, **13/13** pure Rust tests.
Each successful Road arm passed exact full raw model, native read-only,
changed clean original-pin re-open. Dirty refusal and actual verified
clean reopen must not be conflated with native log replay or crash recovery.
