# Unique native expected cohort, immutable predecessor lease

[Design and invariants](DESIGN.md). Stacks on #92. Explicit opt-in
`ordinary_owned_cohort=1` requires the existing typed ordinary metadata
transaction, compiled/scatter and checked metadata wave flags; old defaults
remain. This is a private metadata ownership change in the validated
fixed-file synthetic profile, not a DATA transport, general writable driver,
new on-disk journal protocol, or native restart replay.

## Implementation

`owner.rs`/`owner_ffi.rs` own the stable existing expected cohort and its
sole mutation/release right after initial capture and coordinate binding.
Remaining existing native ownership/census/projection admission still must
succeed before any write is enabled. Every C expected-cohort reader now
has a `const` view; the legacy/copy control retains an editable alias,
the owner mode never does. Its exact old metadata pages are borrowed from
unique immutable wire ownership during a serialized nonzero-token lease.
The existing C physical comparisons consume those exact bytes. The two
new page candidates are still independently prepared and validated. Before
private publication, C checks the predecessor pointer is the exact expected
wire coordinate, checks actual predecessor/completion/flush/successor/
errseq as before, and retires all pending views and token. Only the owner
then updates its two exact bound wire regions; wrong token or failed phase
poisons it. No mutable C alias or hidden write-through is admitted in owned
mode. The same allocator frees the original allocation only once the owner
returns its release right; QEMU rejects the warning on any mismatch.

Full diagnostic shadow is stronger than #92: alongside the original full
decoded producer, independently bind the unchanged #92 copy-based typed
engine to a **separate complete expected bundle**. Compare both complete
cohorts, both proposed full wire pairs/physical coordinates, and both leased
predecessor pages against the actual independent copies. Recheck before
metadata application, before publication and after both owners advance;
exactly five full comparisons per committed shadow transition. A shadow
disagreement or any real I/O error is terminal, no fallback after mutation.
Extra shadow storage/time entirely separate from normal mode.

## Reproduction

Same isolated unprivileged research guest toolchain (Rust 1.100.1, Arch
7.3.8-arch1-1 headers/kernel, QEMU TCG, matching stock ntfs3), repository
`RK_SWAP_*` environment and `POOL_TIMING_LOCK`. Generate in a **fresh** OUT
outside the checkout. Never direct to a real device or install/load on the
host kernel. Every trial uses a seeded disposable regular 128-MiB file.

```sh
python3 -B research/standard-native-cohort-lease/stage.py --out "$OUT" > manifest.json
make -C "$RK_SWAP_MODULES/build" M="$OUT" RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" -j2 modules
w=research/standard-direct-writer/test.py
old=ordinary-scatter-compiled-wave
copy=ordinary-scatter-compiled-wave-typed
own=ordinary-scatter-compiled-wave-typed-owned
python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes "$own-shadow" --calls 1 --second-session --output shadow-second.json
python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes "$own-shadow" --calls 8 --cache-stress --output cache-stress.json
for group in 1 4; do
  python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes "$own-shadow" --calls 64 --fsync-every "$group" --scatter-workload --output "shadow-g$group.json"
  python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes "$old" "$copy" "$own" --calls 8 --fsync-every "$group" --scatter-workload --trace-budget --output "trace-g$group.json"
  python3 -B "$w" --module "$OUT/rust_ntfs.ko" --density sparse dense --modes "$old" "$copy" "$own" ntfs3 --calls 64 --fsync-every "$group" --scatter-workload --trials 4 --output "matrix-g$group.json"
  python3 -B research/standard-native-cohort-lease/report.py "matrix-g$group.json" --group "$group"
done
python3 -B research/standard-scatter-epochs/fault.py --module "$OUT/rust_ntfs.ko" --compiled-wave --typed-meta --owned-cohort --density sparse dense --output errors-owned.json
python3 -B research/standard-scatter-epochs/fault.py --module "$OUT/rust_ntfs.ko" --compiled-wave --typed-meta --owned-cohort --owned-shadow --density sparse dense --faults file flush --output errors-owned-shadow.json
python3 -B research/standard-native-meta-txn/guard_fault.py --module "$OUT/rust_ntfs.ko" --modes typed owned owned-shadow --output guard-errors.json
```

The first sparse exact shadow two-session run passed all 6 owner and
independent copy transactions, 30 full cohort/shadow comparisons, successful
native read-only and changed clean original-pin re-open. No mutable C alias,
no current lease token after each clean close. `owner_bytes=9504` vs
`copy_engine_bytes=17688` for #92 (46.27% smaller engine; 8,184 B reduction);
previous old compiled-wave retained workspaces were 44,840 B. Note this
is named retained requested workspace, not total kernel RAM or peak mount
allocation. The common full cohort stays the same size, not discarded;
shadow copies the full separate cohort intentionally (2,475,806 B for this
fixture) plus the unchanged copy engine and full decoded proof. No speed
claim from memory numbers alone. [First proof](results/smoke-second.json).

All 16 existing and new pure Rust tests passed for the same generated
module (old FILE/INDX/guard/full proof tests, wrong/reused/wrapped lease
and terminal poison, exact no partial publication for invalid second
coordinate, disjoint ownership range checks). [Pure tests](results/host-tests.txt).
