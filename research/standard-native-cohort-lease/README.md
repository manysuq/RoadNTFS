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

## Final proof workloads (before timing)

Final module SHA-256
`a8d2d76dc2ac480a8d08f25e1947ca06e3c56c2b1115cc014220426e7aac10c2`.
Same initial admitted immutable seed, native records, control log and actual
DATA contents. Both namespaces and every successful Road run separately
verify full raw physical postimage, native read-only re-open, original-pin
ordinary clean re-open. Independent copy shadow has its own complete
expected bytes (2,475,806 B sparse namespace / 3,734,630 B dense), old native
before-copy state and full decoded predecessor/successor shadow. Each
successful shadow transaction verified its exact typed before/after pair,
full original decoded pair, and all five byte-comparison checkpoints on
both actual private cohorts. No copy- or owner-shadow transaction is
accepted after failed checks. All clean closes and empty reopens have no
pending token and no mutable C alias in owned mode.

| Proof workload | Verified arms | Owner + copy commits | Full independent cohort equality checks |
|---|---:|---:|---:|
| 64 writes, one fsync each | 2 | 132 | 660 |
| 64 scattered writes, fsync per 4 | 2 | 36 | 180 |
| 8 writes with clean cache eviction after each fsync | 2 | 20 | 100 |
| Two distinct changed clean sessions, 1 write each | 2 | 12 | 60 |
| **Total (not counting initial smoke)** | **8** | **200** | **1000** |

Each count also has the independent old fully decoded DIRTY/TIMES/CLEAN
producer; complete native raw images passed independent model. These 1000
comparisons are exact **private cohort comparisons** (not 1000 physical
media reads); the unchanged actual current-scope and predecessor/successor
checks are in addition. This is measured equivalence in the admitted
fixture, not a proof for arbitrary native allocation/namespace changes.
[Separate-session shadow](results/shadow-second.json) ·
[cache eviction](results/cache-stress.json) · [g1 full shadow](results/shadow-g1.json) ·
[g4 full shadow](results/shadow-g4.json).

Physical request traces now compare all three Road modes on exactly the
same 8-pwrite workload and both namespaces. All 12/12 arms verified; no
trace overflow or raw-model deviation. For **each** mode in **each**
namespace: g1 exactly 103 entries, 416 written sectors, 10 flushes; g4
exactly 49 entries, 320 sectors, 4 flushes. Every DATA request completed
before either timestamp home was issued; both FILE and INDX requests were
in flight before first metadata completion in all 60 observed timestamps
(20 each old, copy and owner mode), followed by final checked flush and ACK.
Guard dirty fence completed before first DATA. No changed actual write
paths/counts/order or fallback due to borrowing the predecessor.
These are traced proof cases, not speed samples.
[Trace g1](results/trace-g1.json) · [intervals](results/trace-g1-summary.json)

[Trace g4](results/trace-g4.json) · [intervals](results/trace-g4-summary.json)

## Checked error and release qualification

All **48/48 actual virtual EIO** arms passed the independent full raw allowed
outcome, across the two namespace sizes. No real device or forced crash.
These repeat the previously admitted ordinary synthetic fixtures; there is
no new DATA code in this stage. On error, the owned lease token and const
views are retired and owner state becomes Poisoned. The old copy controls
retain their prior terminal error semantics. No failed metadata/guard epoch
is acknowledged or advances the private expected owner.

| Fixture | Modes | Verified arms |
|---|---|---:|
| Existing first/last DATA member completion, FILE, INDX, shared flush errors | #92 copy and lease | 20 |
| FILE and shared flush errors with both independent full shadows | lease + copy cohort + decoded producer | 4 |
| Opening mirror, opening checked flush, closing mirror, closing checked flush | #92 copy, lease, lease+full shadow | 24 |

For DATA, FILE, INDX or final shared flush error the initial guard committed
but the failed TIMES transaction did not: prepare=2, commit=1, abort=1,
token=0, owner Poisoned; first/repeated fsync and next write EIO(5), zero
acknowledged overwrite batches, next ordinary dirty mount EUCLEAN(117).
For the additional full-shadow fault arms, both the lease owner and
independent old copy owner are poisoned, both committed exactly the prior
opening guard, and the eight expected pre-failure full-cohort checks
matched. For initial guard error no DATA or timestamp group written; for a
closing guard error, the previously successful overwrite/fsync remained
exact and no new clean transaction committed. Observed outcomes identical
between all three modes in both namespaces:

| Guard error | Actual raw primary/mirror after orderly VM finish | Next ordinary mount |
|---|---|---|
| Opening mirror | Dirty / previous clean | Refused EUCLEAN |
| Opening flush | Dirty / dirty | Refused EUCLEAN |
| Closing mirror | Clean / previous dirty | Refused EUCLEAN |
| Closing flush | Clean / clean | Empty clean mount accepted |

In the closing-flush case the earlier fsync was already successful and both
clean guard writes happened to be readable after normal QEMU shutdown even
though their final flush returned EIO and checked shutdown failed. The
owner did not advance/ack that clean transition; a fresh actual clean
image is not dirty recovery. Dirty or mismatched guard images still refused.
On the full-shadow guard failures the independent old copy state is also
Poisoned with the same count of successful publications (zero on opening,
two on closing); exactly 3/13 full-cohort checks before those injected
failures. All 48 full raw images preserved the exact allowed native bytes,
not just logical file content. The lease lifetime and allocation release
check also stayed clean across all successful/failed normal unmounts and
remount attempts (no kernel warnings in the harness).

[Owned ordinary errors](results/errors-owned.json) · [copy control](results/errors-copy.json) ·
[owned + separate shadow errors](results/errors-owned-shadow.json) · [guard errors](results/guard-errors.json).

## Counterbalanced speed qualification and decision

All **64/64 timing arms** passed the exact verification and complete matrix
validator. Four rotated repetitions for each namespace/group; every mode
occupies each of the four positions exactly once. Every arm makes the same
64 disjoint/scattered 16-KiB pwrite calls (1 MiB) with the same fixture
seed, followed by fsync per one or per four calls. No shadow or tracing
overhead in the timing runs. All 48 Road arms use the same new module
binary and every Road mode has exact raw postimage, native read-only and
clean original-pin ordinary reopen. Stock ntfs3 provides a matching
logical workload control; its different metadata/guard obligations are
not an assertion of equal durability.

Median elapsed time (ms, lower better; warm measurement includes
the complete fixture's sync/drain path as before):

| Workload / namespace | Old compiled wave | #92 typed copy | #93 typed owner | Stock ntfs3 |
|---|---:|---:|---:|---:|
| g1 sparse | 125.27 | 139.41 | 144.02 | 85.45 |
| g1 dense | 162.39 | 154.97 | 136.25 | 94.93 |
| g4 sparse | 65.49 | 69.49 | 74.51 | 54.37 |
| g4 dense | 72.90 | 77.51 | 67.66 | 50.25 |

Owner / old compiled warm time paired ratios across all 16 matched sets:
0.6438–1.3497 (median 1.0979; 6/16 faster). Owner / #92 copy:
0.7026–1.3973 (median 0.9644; 10/16 faster). Owner / stock
0.7365–2.1357 (median 1.3883; 3/16 faster). Namespace medians
suggest improvement versus old in dense cases and regression in sparse
cases, not a consistent gain across repetitions. Do not select only the
best samples. The unchanged actual DATA call timing, unchanged capture
timing, and metadata I/O timing also vary substantially between arms;
there is no basis to assign each timing difference to ownership alone.

All three Road paths use exactly 3,104 written sectors / 66 flushes
(g1) and 2,336 sectors / 18 flushes (g4), in every timing arm. Stock
uses 2,976–3,072 sectors / 65 flushes (g1), 2,304 / 17 (g4).
The two Road opening/closing guard transitions and every ordinary
checked durability boundary are still counted. The owner's retained
metadata engine is deterministically 9,504 B versus 17,688 B in #92
and 44,840 B old (46.27% and 78.80% reductions, respectively); the
complete common expected cohort remains allocated. These are storage
and actual-copy-removal results, **not** a throughput or total RAM claim.

Observed component medians (ms across all epochs including guard where
indicated), old / copy / owner:

| Workload | All producer preparation | Recurring stamp preparation | Stamp actual apply | Unchanged DATA calls |
|---|---:|---:|---:|---:|
| g1 sparse | 5.57 / 5.59 / 9.03 | 4.29 / 4.94 / 8.23 | 43.07 / 53.72 / 51.68 | 28.13 / 26.75 / 30.48 |
| g1 dense | 6.69 / 6.41 / 5.49 | 5.33 / 5.83 / 4.81 | 61.32 / 57.20 / 49.88 | 36.71 / 32.87 / 30.02 |
| g4 sparse | 3.86 / 3.52 / 3.38 | 2.60 / 2.87 / 2.66 | 12.48 / 14.25 / 14.71 | 12.56 / 13.13 / 14.42 |
| g4 dense | 4.03 / 3.01 / 3.41 | 2.25 / 2.44 / 2.75 | 13.38 / 15.39 / 13.25 | 12.68 / 16.81 / 12.73 |

Warm latency includes far more than private producer preparation.
Eliminating the predecessor copy is an architectural simplification with
measured storage benefit; remaining actual metadata apply, checks,
and flushes are still much larger than copy preparation for g1.
The owner is **not promoted** to default or adopted as the speed
baseline. Keep old compiled wave as the speed comparator and preserve
the owned design as independently verified opt-in research. The next
substantial candidate is a transaction-scoped checked pin/lifetime
for the selected native metadata objects, avoiding duplicate cache
access/representation while retaining the real predecessor and successor
comparisons and checked completion/fences. Do not replace physical checks
with expected-cohort equality, or reinterpret dirty refusal as recovery.
No real device, arbitrary native writable operation, forced-crash
recovery, or generic filesystem speed is established here.

[Raw g1](results/matrix-g1.json) · [g1 matched summary](results/matrix-g1-summary.json) ·
[Raw g4](results/matrix-g4.json) · [g4 matched summary](results/matrix-g4-summary.json).
