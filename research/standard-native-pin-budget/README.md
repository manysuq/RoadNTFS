# Native metadata pin lifecycle: feasibility gate (no runtime change)

**Decision: defer the pin-based fast path.** A typed lifetime for selected
actual FILE/INDX references is a useful eventual architecture boundary,
but not a solution to the measured warm overwrite gap. Keep the existing
ordinary compiled wave as comparator and #93 owner opt-in. No durability
or mode changes, no host/physical-disk runs, no DATA experiment.

## Reproducible evidence

This is new analysis of the already executed and verified #93 matrix
([g1 raw](../standard-native-cohort-lease/results/matrix-g1.json),
[g4 raw](../standard-native-cohort-lease/results/matrix-g4.json)), **not**
64 new experiments. Same Arch 7.3.8 / Rust 1.100.1, isolated QEMU TCG
generated regular 128-MiB images, exact same Road module and seed per
namespace, matching guest binaries, four counterbalanced repetitions
per case/mode. Workload: 64 scattered 16-KiB pwrite calls (1 MiB),
fsync individually (g1) or every four (g4); warm includes normal close
and drain. All 48 Road arms previously passed native complete raw image,
native RO and clean original-pin reopens; 16 stock arms passed the
matched logical test. The additional 200 independent #93 shadow
transactions / 1000 full cohort comparisons, 12 physical traces,
48 synthetic EIO cases and 16 pure tests are unchanged evidence, NOT
tests of the unimplemented lifecycle below.

```sh
python3 -B research/standard-native-pin-budget/report.py --verify \
  research/standard-native-pin-budget/budget.json
```

[Exact reproducible budget & paired samples](budget.json) verifies input
SHA-256, full existing matrix validator, every matched arm, exact current
bytes/coverage, hot/fallback counts, selected metadata/flush counts,
timer containment and complete fixture identity. It refuses incomplete
or altered prior data. No extrapolation to a real SSD or general NTFS.

## Repeated selected-group acquisition

Audit exact #93 module SHA-256
`a8d2d76dc2ac480a8d08f25e1947ca06e3c56c2b1115cc014220426e7aac10c2`.
Regenerate using [stage #93](../standard-native-cohort-lease/stage.py).
Reviewed generated sources:

| File | SHA-256 |
|---|---|
| direct_writer_kernel.h | 6e7f4737d0f29966b570e449a9da94be193d8b28ab9803976fe95a8305f675b9 |
| direct_capture_kernel.h | ad16f6f027cfcb4a552d8690144ad72a424dc1246cb3d36364633b923fecece8 |
| direct_compare_kernel.h | c48d618e752bbb3b9c64d7d30868c729e08f816cf2699555584dc7523c28d99c |
| ordinary_kernel.h | c880b7001d9b90bdcd93f07a34070100c8a41b4484cf99cf0109d4be2a3e5776 |
| native_validation.h | fd3fb6357393c2d28858de00369f118122ca4a1ab5d8540aa7a2b5e745ef10e0 |

A successful ordinary timestamp transaction already separates preparation,
application/completion and publication boundaries:

1. Whole scoped **actual** admission under the mount write lock
   requires all 81/82 pages from the selected exact native plan
   (`direct_ordinary_admission`, `direct_compare_plan`). Its current
   selected FILE/INDX groups are only two amongst many needed native
   dependencies ([scope derivation](../standard-ordinary-scoped/scope.rs)).
   This precedes guard, preparation and already existing DATA completion;
   it cannot substitute for pre-change checking.
2. `direct_apply` verifies actual physical/wire coordinates, projection,
   private predecessor relationships and full **actual** predecessors
   with `direct_scalar_equal` / `rntfs_direct_locked_read`. For each
   page it acquires a BH via `sb_bread`, gets the folio, takes both
   locks, copies to scratch, releases locks and references, compares bytes.
3. `direct_wave_try` / `direct_pair_pin` then acquires each selected
   BH+folio again, allocates normal BIO bookkeeping before locking,
   locks both in the existing safe sorted trylock order, checks current
   identity/state and full predecessors again. Existing metadata I/O
   path and both checked completions, full successors under locks,
   release refs. Pre-mutation contention fallback alone is allowed.
4. Existing checked `fence(sb)`, both actual successor bytes compared
   independently via `direct_scalar_equal` (new lookup), original
   errseq and exact private state publication. DIRTY/CLEAN use a
   distinct normal writeback path and are outside proposed earliest slice.

Sharing two refs could avoid two full 4-KiB selected page lookups
and scratch copies per group, per TIMES epoch (four across two
groups). Source call-count model only: baseline 6 `sb_bread` acquisitions
per timestamp (384 g1, 96 g4); candidate 2 (128 or 32). These are not new
measured counters. Preserve eight complete actual byte comparisons per
timestamp (two preflight, two under pre-change locks, two after I/O
completion, two after fence), 32 KiB per epoch. #93 already removed
private expected predecessor copies without modifying actual checks.

In **all 64 prior timing arms actual warm read sectors were zero**, and
all 48 Road arms had exact scope 100% hot/no fallback (5265 / 5330
actual scope page checks g1; 1377 / 1394 g4 in sparse/dense). Zero
wave fallbacks. Sharing refs would not remove observed warm device
reads. The relevant cost is lookup/reference/lock/representation.

## Quantified cost vs observed gap

Inclusive TIMES envelope = measured TIMES.pre_ns + TIMES.post_ns +
wave.pin_ns. It **overcounts** possible savings because these timers
cover required physical comparisons, coordinates/projection,
publication, errseq, lock operations, BIO allocation, more. Broader
envelope adds opening/closing guard pre/post (though those aren't in
proposed TIMES-only slice). No double counting enclosing transport.
Uninstrumented guard transport acquisition not separately measured;
not a rigorous hardware-independent speed bound. Subtract entire
envelope per matched arm as **counterfactual arithmetic**, then
take median. A safe implementation must still pay for required checks,
refs, locks. A second even more unrealistic calculation additionally
removes **all** scope validation including close, not just selected
groups; explicitly forbidden as an implementation shortcut.

All times ms (lower better). Old = compiled-wave, copy = #92 typed
copy, owner = #93 typed owner.

| Workload | Mode | Warm | TIMES envelope | Broader envelope | Warm minus broader | Actual stock warm |
|---|---|---:|---:|---:|---:|---:|
| g1 sparse | old | 125.27 | 4.39 | 4.82 | 120.44 | 85.45 |
| | copy | 139.41 | 5.71 | 6.35 | 133.06 | 85.45 |
| | owner | 144.02 | 5.36 | 5.99 | 138.03 | 85.45 |
| g1 dense | old | 162.39 | 5.26 | 5.76 | 156.75 | 94.93 |
| | copy | 154.97 | 6.07 | 6.83 | 148.15 | 94.93 |
| | owner | 136.25 | 4.73 | 5.36 | 130.90 | 94.93 |
| g4 sparse | old | 65.49 | 1.51 | 1.91 | 63.59 | 54.37 |
| | copy | 69.49 | 1.92 | 2.86 | 66.67 | 54.37 |
| | owner | 74.51 | 2.37 | 3.12 | 71.38 | 54.37 |
| g4 dense | old | 72.90 | 1.58 | 1.97 | 71.00 | 50.25 |
| | copy | 77.51 | 1.91 | 2.68 | 74.60 | 50.25 |
| | owner | 67.66 | 1.71 | 2.49 | 64.81 | 50.25 |

Broader budget is only 2.61–3.85% of paired old warm time by case median
percentages (2.61–4.66% over all modes/cases). It does not turn **any**
of 16 matched old arms from a stock loss into a win (2/16 observed wins
both actual and hypothetical). Fastest Road case medians are old sparse,
owner dense. Even pretending broader budget **and all actual scope**
vanish, the lowest remaining case median from any Road mode is:
109.19 / 119.40 / 59.87 / 61.41 ms for g1 sparse/dense, g4 sparse/dense,
respectively, versus stock 85.45 / 94.93 / 54.37 / 50.25 ms.

Actual old median metadata transport 25.45 / 32.95 / 10.18 / 13.41 ms;
checked metadata flush 22.51 / 33.18 / 8.84 / 9.57 ms. Transport includes
wave pin; do **not** add it twice. Existing wave completion join alone
16.79 / 22.83 / 4.42 / 4.49 ms. They vastly exceed ref-only prospects.
Wave already overlaps two selected groups in physical trace; all
Road modes write exactly 3104 sectors and 66 checked flushes (g1)
or 2336 / 18 (g4). Stock uses 65 / 17 flushes and different
timestamp/guard write counts. Its file/inode code caches native
metadata/extent state and doesn't repeat our large scope validation;
final flush return handling differs. See [matched-kernel source and
physical trace analysis](../standard-ordinary-cost/source-comparison.md).
This is a comparator, not interchangeable authority or identical durability.

## Decision and next work

Pin-based refactoring is reasonable as part of broader native object
correctness/operation support, or if a representative workload measures
substantially expensive reacquisition. Not a sensible isolated
latency-driven patch now. [Design and acceptance gate](DESIGN.md) preserves
all invariants. Larger useful next work is transaction semantics for
independently validated native metadata mutations, native restart/recovery
design and richer user-relevant workloads. Do not equate dirty mount
refusal with recovery. Sequential successful fsyncs require checked
physical ordered fences and I/O; cache-reference work doesn't remove
that measured cost. No speed claim, code or changed default in this audit.
