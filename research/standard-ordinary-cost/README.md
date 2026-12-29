# Ordinary fsync cost, contract comparison and critical path

Diagnostic stacked on #90. This stage intentionally changes **no write path**,
block mapping, lock discipline, ordering, guard transition, flush, successor
comparison or error acknowledgment. No new DATA transport is introduced. The generated module adds elapsed counters around the existing
checked ordinary path only; the same user `pwrite` / `fsync` / close and exact
physical image oracle are used. Stock uses the same prepared workload, checks
final logical bytes/metadata and native read-only re-open, not the research
private byte layout. Only generated regular files in disposable QEMU guests,
no actual device, no host-module installation, no dirty recovery claim.

## Reproduction

Use the existing unprivileged research guest toolchain (Rust 1.100.1, Arch
7.3.8-arch1-1 headers/kernel, QEMU TCG, matching stock ntfs3), repository
`RK_SWAP_*` environment and `POOL_TIMING_LOCK`. In a fresh OUT directory:

```sh
python3 -B research/standard-ordinary-cost/stage.py --out "$OUT" > manifest.json
make -C "$RK_SWAP_MODULES/build" M="$OUT" RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" -j2 modules
w=research/standard-direct-writer/test.py
for i in 1 4; do
  python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes ordinary-scatter-compiled-wave ntfs3 --calls 64 --fsync-every "$i" --scatter-workload --trials 4 --output "matrix-g$i.json"
  python3 -B research/standard-ordinary-cost/report.py "matrix-g$i.json" --group "$i"
done
# Separate trace runs, not speed measurements; maximum eight writes.
python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes ordinary-scatter-compiled-wave ntfs3 --calls 8 --fsync-every 4 --scatter-workload --trace-budget --output trace-g4.json
python3 -B research/standard-ordinary-cost/trace_report.py trace-g4.json
python3 -B research/standard-scatter-epochs/fault.py --module "$OUT/rust_ntfs.ko" --compiled-wave --density sparse dense --faults file indx flush --output errors.json
```

All timed runs: 64 identical scattered 16-KiB overwrites (1 MiB) into the same
initialized fixed-size 16-MiB target, fresh identical seed per namespace,
sparse 25 keys / dense 1049 keys, four rotating paired trials. Initial mount,
64 pwrite calls and fsync (each or every four), final quiescent drain. No tracefs
markers in the timed arms. Existing module exact metadata proof, mapped owner
checks, full ordinary scope comparison and physical full-image oracle remain.
`phase_budget` records partitioned elapsed scopes inside the same existing
`standard_publish_locked`; no on-device DATA implementation is added or
changed. Scope excludes the final unmount check (which remains); `map_ns`
includes owner mapping/projection tests and rank normalization; `guard_ns`
includes opening guard transaction and trivial check on subsequent epochs.
Per-phase `metadata` prepare plus apply arrays index 0=DIRTY, 1=TIMES, 2=CLEAN.
Apply includes precheck, transport, checked flush and postcheck; these nested
scopes must not be added again to the enclosing `times_ns`/`guard_ns`. Timing
is guest wall duration, not cycle count or independent physical NAND latency.
The instrumented binary adds a few clock reads; it is not a speed promotion.

## Verified single-sync matrix

All sixteen isolated runs were verified, with zero metadata wave fallbacks.
Totals include final drain. Per-arm medians (four samples), ms:

| Fixture | Road warm | ntfs3 warm | Road first fsync | ntfs3 first fsync | Road steady median fsync* | ntfs3 steady median fsync* |
|---|---:|---:|---:|---:|---:|---:|
| Sparse | 131.59 | 91.16 | 19.19 | 8.93 | 1.233 | 0.907 |
| Dense | 146.72 | 87.05 | 19.12 | 10.22 | 1.398 | 0.883 |

* Median across per-run medians excluding the first fsync. The single-fsync
Road/ntfs3 warm ratios over individual paired trials are 1.160, 2.020, 1.427,
1.498 (sparse), and 1.505, 1.631, 1.747, 1.261 (dense), not a universal ratio.

| Named Road phase across all 64 fsyncs, median ms | Sparse | Dense |
|---|---:|---:|
| Ordinary scope verification | 10.80 | 12.10 |
| Map/ownership and rank | 0.35 | 0.30 |
| Native stamp generation | 4.35 | 4.80 |
| Existing checked DATA call | 27.99 | 31.67 |
| TIMES metadata predecessor + successor check (nested) | 3.19† | 3.34† |
| TIMES transport (nested) | 22.04 | 23.50 |
| TIMES checked flush (nested) | 20.51 | 25.63 |
| One open and one close guard transaction incl prepare/apply | 11.07 | 10.35 |
| Combined recurring named verification/preparation budget | 18.54 | 20.78 |

† Sum of independent medians, for description only; the combined budget is
computed per arm before taking its median. Verification is not optional.
The per-pair measured warm excess median is 41.47/49.07 ms. Even if every
nanosecond of the named recurring verification/preparation work magically
cost zero, keeping all other elapsed phases fixed (an illustrative impossible
subtraction, not a prediction), Road would still be slower in **7 of 8**
paired observations. In those trials the remaining excess is 6.30–59.53 ms;
only sparse trial 1 crosses parity by 0.73 ms. Proof-only microoptimization
cannot be assumed to solve this measured gap. The real extra guard cycle is
also distinct from recurring costs and cannot be deleted while retaining the
current contract.

[Raw matrix](results/matrix-g1.json) · [Paired phase calculations](results/matrix-g1-summary.json)

## Independent source and request ordering

[Source audit of matching Linux v7.3.8](source-comparison.md). In stock's
successful fixed-size overwrite path, there is no equivalent exact scope
proof. Its fsync syncs file/inode/parent/device state but does not propagate
the final flush return in the inspected source. This does not establish a
blanket difference in real-media reliability or make dirty refusal recovery.

In the separate 8-write sparse, fsync-per-four trace there were no dropped
entries (Road 49, stock 38), exact expected DATA sectors for both arms,
verified complete Road postimage, and native read-only verification for both.
Road first epoch: both guard blocks completed, one flush completed, DATA
requests completed, then both timestamp home requests issued **before either
completed**, followed by checked flush and ACK. Same ordering in the next
epoch without the initial guard. The two stock timestamp home requests were
sequential, but stock submitted no guard writes on either epoch or drain.
Road completed 320 written sectors/4 flushes, stock 288 sectors/3 flushes.
The guard transition accounts for the exact extra 32 written sectors and
one extra **session-wide** flush in this example. The device order confirms
we already exploited the two permitted independent metadata requests; no
reason to blindly add another wave. Small traced intervals are reported for
context only, not superior throughput or stock fault behavior.

[Full paired trace with classification](results/trace-g4-sparse.json) · [Intervals](results/trace-g4-sparse-summary.json)

## Verified group-of-four matrix

All sixteen isolated group-of-four arms passed, again no wave fallback; 16
fsync calls per MiB instead of 64. Same rotated trial design. The steady
median is again computed excluding first fsync. Times in ms (warm incl drain):

| Fixture | Road warm | ntfs3 warm | Road first fsync | ntfs3 first fsync | Road steady fsync | ntfs3 steady fsync |
|---|---:|---:|---:|---:|---:|---:|
| Sparse | 65.22 | 43.59 | 17.66 | 9.85 | 1.569 | 1.133 |
| Dense | 67.03 | 44.43 | 18.55 | 9.36 | 1.690 | 1.167 |

| Named Road phase across 16 fsyncs, median ms | Sparse | Dense |
|---|---:|---:|
| Ordinary scope verification | 3.24 | 3.46 |
| Map/ownership and rank | 0.20 | 0.28 |
| Native stamp generation | 2.67 | 2.69 |
| Existing checked DATA call | 12.17 | 12.11 |
| TIMES metadata predecessor + successor check (nested) | 0.88† | 0.99† |
| TIMES transport (nested) | 5.32 | 5.59 |
| TIMES checked flush (nested) | 5.28 | 5.75 |
| One open and one close guard transaction incl prepare/apply | 9.87 | 10.71 |
| Combined recurring named verification/preparation budget | 6.99 | 7.53 |

Road/stock paired warm ratios: sparse 1.524, 1.341, 1.598, 1.474; dense
1.443, 1.492, 1.612, 1.525. Every paired run favors stock here. Median
paired warm excess 20.38/22.60 ms; unrealistically subtracting the entire
recurring named check/producer cost still leaves an excess of 10.41–20.78 ms
in **8 of 8** pairs. Combining the two workload widths, 15/16 pairs remain
slower under that optimistic arithmetic assumption. This does not place
an upper bound on a redesigned system or account for interactions/caches.
It does establish that simply rewriting existing checks into faster Rust,
without a structural change, cannot be relied on to close the observed gap.

The grouped workloads did not reduce their application's durability demand:
16 exact acknowledged epochs, 2336 written sectors, 18 checked flushes for
Road including both guard transitions. Stock wrote 2304 sectors and issued
17 flushes here. Per-pair warm medians changed across earlier host runs,
including the better #90 sample; do not present one selected run as a
stable performance gain or equate plain source code with all media.

[Raw matrix](results/matrix-g4.json) · [Paired phase calculations](results/matrix-g4-summary.json)

### Next structural work, not a speculative optimization

The dominant differences are at the durability boundary, not the pwrite
loop: in the one-sync matrices pwrite sums were only ~9–10 ms for both,
and at group-four ~7–8 ms. Additional guard cycle and verified metadata
processing are real obligations. Per-epoch DATA call is timed unchanged,
not replaced. On this host the existing concurrent metadata submissions
are already effective at putting both writes in flight. Moving guard work
from the first fsync into mount/pwrite would shift timing, not improve
end-to-end cost. Dropping exact checks, bypassing ordinary error checks or
reducing the acknowledged flush obligations is not an allowed optimization.

Recommended next large step is the typed native-metadata ownership layer in
[source-comparison.md](source-comparison.md), with an independent full current
comparison in shadow, then proving that every supported transition maintains
the actual live ownership and exact successor of the affected cache objects.
For now retain the old write path and the instrumented build as a diagnostic,
not a promoted default. No hardware- or implementation-independent lower
bound on latency follows from these limited synthetic measurements, just a
measured cost/contract boundary and an architectural direction.

## Trace replication and fault qualification

The extra matched trace batches exercised eight writes with each fsync in
both namespaces and grouped writes in the dense namespace. All 8 trace
arms across both widths/native scopes verified; every trace buffer's
reported written-entry count exactly matched its recorded count.

| Workload + namespace | Road trace entries | Stock entries | Road/stock written sectors | Road/stock flushes | Road/stock metadata overlaps |
|---|---:|---:|---:|---:|---:|
| 8 separate fsync, sparse | 103 | 92 | 416 / 384 | 10 / 9 | 8/8 / 0/8 |
| 8 separate fsync, dense | 103 | 92 | 416 / 384 | 10 / 9 | 8/8 / 0/8 |
| 2 grouped fsync, sparse | 49 | 38 | 320 / 288 | 4 / 3 | 2/2 / 0/2 |
| 2 grouped fsync, dense | 49 | 38 | 320 / 288 | 4 / 3 | 2/2 / 0/2 |

Road exact physical write sets, independent of any internal driver counter:
all DATA completed before timestamp FILE/INDX issue; both timestamp writes
issued before first timestamp completion in 20/20 epochs; both completed
before the last flush and its completion preceded user ACK. Stock FILE/INDX
issued serially in these 20 traced epochs. For Road two complete 4-KiB
native guard pages+fence occurred before first DATA and two+fence at drain;
stock issued no writes to the corresponding guard pages anywhere in these
small traces. These are complete trace-derived request orderings, not a
physical device latency claim. `trace-g1*.json` and `trace-g4-*.json`
contain the full filtered trace for independent reprocessing.

The same instrumented module passed **6/6 real QEMU error-injection**
scenarios: write error of FILE, write error of INDX, final shared flush
error, each sparse and dense. In all cases first fsync, repeated fsync, and
subsequent write returned EIO (5); zero write epochs acknowledged; ordinary
dirty reopen returned EUCLEAN (117). Both native guard groups remained
exactly dirty and the full raw image matched the independently constructed
allowed outcome. No fallback to old metadata transport. A normal shutdown
may make previously completed writes readable after a failed device flush,
which does not create an acknowledgment. `close()` returning zero does not
undo the preceding fsync error. The test shows **dirty refusal, not replay,
recovery, or atomic all-or-nothing persistent update**. See
[error evidence](results/metadata-errors.json).

The 11 existing pure Rust semantic tests also passed for the generated
instrumented source (`rustc --edition=2021 -O -Clinker-features=-lld --test
.../direct_native/lib.rs`, using the cloud's available BFD linker for this
userspace test only). [Test log](results/host-tests.txt).

## Instrumentation overhead sanity control

To check the diagnostic clock reads are not a new systematic slowdown, compare
this stage to the exact earlier #90 uninstrumented binary (`stage.py` from
`standard-cold-census`, module SHA-256
`ec0b01c478182996c6c940ff5478c7e172a667ca60858d301eacf14e6ce0d114`).
The profile module SHA-256 is
`44695dc82dc9cca0b18d19ab92ccc948b5ade8bda365182819950c6d3eb6c9b0`.
Same executable for both arms, same flags and existing scatter+compiled+wave
semantics; the runner's `-reference` mode selects only the old module.

```sh
# REF is a separate build of the uninstrumented #90 stage
for i in 1 4; do
  python3 -B "$w" --module "$OUT/rust_ntfs.ko" --baseline "$REF/rust_ntfs.ko" --density sparse dense --modes ordinary-scatter-compiled-wave ordinary-scatter-compiled-wave-reference --calls 64 --fsync-every "$i" --scatter-workload --trials 2 --output "instrument-control-g$i.json"
  python3 -B research/standard-ordinary-cost/instrument_report.py "instrument-control-g$i.json" --group "$i"
done
```

All 16 additional arms passed raw equality + both clean read-only and original
pin rereads, with eight counterbalanced two-arm pairs. Profiled minus
uninstrumented warm time (ms):

| Workload | Sparse trial 1 / 2 | Dense trial 1 / 2 |
|---|---:|---:|
| Every write fsync | +0.46 / −16.62 | −1.86 / −26.49 |
| Every 4 writes fsync | −12.79 / +4.44 | −4.62 / −10.79 |

Profiling is not consistently slower in these controls, and especially not by
the entire stock gap. That does NOT establish zero overhead, and certainly
is not an optimization benefit of the added timers: the profile-only change
cannot explain these randomly opposing magnitudes as improved algorithms.
The virtual host and run order cause real variance; retain every pair. A more
precise CPU/physical-device attribution would require another controlled
host and many more repetitions, not subtracting cross-run medians.

[Single-fsync control](results/instrument-control-g1.json) · [summary](results/instrument-control-g1-summary.json)

[Grouped control](results/instrument-control-g4.json) · [summary](results/instrument-control-g4-summary.json)

Final evidence: 32 already-checked matched stock/ordinary timing arms, 16
instrumentation-control arms, 8 trace-only arms, 6 actual virtual error
cases, 11 pure semantic tests. All passed the relevant independent oracle.
No faster default or new durability/recovery feature is claimed.
