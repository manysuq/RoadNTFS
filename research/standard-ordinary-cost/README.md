# Ordinary fsync cost, contract comparison and critical path

Diagnostic stacked on #90. This stage intentionally changes **no write path**,
block mapping, lock discipline, ordering, guard transition, flush, successor
comparison or error acknowledgment. The abandoned direct DATA experiment is
not resumed. The generated module adds elapsed counters around the existing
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
