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
