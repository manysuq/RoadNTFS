# Wider checked native S layout: final ordinary matched results

## Scope and build

[Design and invariants](S-LAYOUT.md). Only the registered preallocated
two-owner, ordinary, regular-file 128-MiB synthetic QEMU research profile.
No real disks, host module load, interrupted-operation experiments or
production qualification. Neither the old exact fixed witness, the two
stable publication phases, nor the live native owner/bitmap census is
removed. The new S wire/layout modes are opt-in. The original origin
basis cap, old parser's normal stack run bound and default RWM1 relation
stay unchanged. Existing unclosed selected F still refuses mount.

The cloud computer reset after #62; restored public source and official
package kit (Arch Linux 7.3.8, distro kernel/stock GCC16.2.1, Rust1.100.1,
pahole1.32, Debian GCC14.2.0 for the Road C shim, QEMU10.0.13 TCG,
Debian 2022.10.3 ntfs-3g utilities). Virtio-blk cache=none, two virtual
CPUs, 512 MiB RAM. Rebuild through the canonical `stage.py` path, no
generated source edits. Final kernel tree in public commit
`34e1787ac972d5caed7da890dc0c8a39e6f1c598` (tree
`6556f277e6af36631f1c45a29ea5f4039757d87a`), [staged source hashes](s-layout-tested-sources.json),
module SHA256 `dd4bda7f8fc21c3873c8b6d7f1ee3f49c29a3910971b4e5ab2256a73fa5903fd`.
Same module used for every Road timed variant; stock module SHA256
`a60e0cbc2451d776dd68ba785f37690edac80d84c9212c2a268547e8ff371c40`.
Compiler frame measurements and the bounded private map workspace are
in the design. The [development smoke](s-layout-development-smoke.json)
(4 timed ordinary runs, initial module `0f1bc952…`) is retained and not
included in final timing. Pure Rust tests: 5 passed, including original
relation/geometry/500 exchanges per tail shape and two additional
[standalone tests](s_layout_bounds.rs) proving actual combined-capacity
refusal preserves predecessor, and a valid canonical two-owner partition
with unchanged target but a wrong reserve complement is NOT the same
transaction. This is a pure map test, not a disk fault test.

## Matched high-entropy matrix

Two rotated trials of each density (77 and 1101 MFT records) and trace,
legacy 32-run prefix S with the #62 raw fixed-pipeline and late fallback,
96-run wider prefix, 96-run adaptive (up to seven reserve choices), and
stock ntfs3. **All modes use identical seed bytes per case, the same
executable, same high-entropy deterministic NEW data, 64×16 KiB, and
fsync after every pwrite**, with the final native checkpoint/close included.
The pressure trace writes 64 separated ranges (13 pages apart). The revisit
trace writes 16 adjacent ranges, then 24 separated ranges, then revisits
those 16 adjacent original ranges and finishes with eight separated writes.
No compression enabled. Width, position, data and fsync grouping are equal;
only Road route/selection policy differs. Independent pagewise model
reconstructs both complete native FILEs, full DATA/reserve/bitmap/SI and
relative selector bytes, actual reserve offsets, C epochs and F pipeline
witnesses. All 32 timed runs passed; 24 full exact Road postimages and 32
independent stock read-only reopens matched, including complete native
streams and their logical EOF. Warm runs measure from file-open to final
drain/close/unmount, cold includes mount/open; summed fsync excludes
pwrite and the last clean close. Values are two-trial medians in ms.

| trace / MFT | driver | S / F | mount/open | warm through close | cold | sum fsync | written KiB / flush |
|---|---|---:|---:|---:|---:|---:|---:|
| pressure / 77 | legacy | 14 / 50 | 290.14 | 458.58 | 748.71 | 416.98 | 3400 / 139 |
| pressure / 77 | wide prefix | 46 / 18 | 284.87 | 444.90 | 729.77 | 403.06 | 2256 / 139 |
| pressure / 77 | adaptive | 46 / 18 | 292.86 | 429.77 | 722.63 | 376.37 | 2256 / 139 |
| pressure / 77 | ntfs3 | — | 44.03 | 208.85 | 252.88 | 186.63 | 1524 / 65 |
| pressure / 1101 | legacy | 14 / 50 | 379.30 | 559.42 | 938.72 | 493.08 | 3400 / 139 |
| pressure / 1101 | wide prefix | 46 / 18 | 363.99 | 503.11 | 867.10 | 459.50 | 2256 / 139 |
| pressure / 1101 | adaptive | 46 / 18 | 362.22 | 474.32 | 836.54 | 434.42 | 2256 / 139 |
| pressure / 1101 | ntfs3 | — | 48.28 | 225.48 | 273.77 | 199.55 | 1536 / 65 |
| revisit / 77 | legacy | 30 / 34 | 307.22 | 400.24 | 707.46 | 361.25 | 2840 / 141 |
| revisit / 77 | wide prefix | 64 / 0 | 277.95 | 425.14 | 703.09 | 382.82 | 1600 / 137 |
| revisit / 77 | adaptive | 64 / 0 | 268.42 | 390.38 | 658.80 | 348.14 | 1600 / 137 |
| revisit / 77 | ntfs3 | — | 44.25 | 237.98 | 282.22 | 216.18 | 1536 / 65 |
| revisit / 1101 | legacy | 30 / 34 | 406.76 | 482.76 | 889.52 | 440.08 | 2840 / 141 |
| revisit / 1101 | wide prefix | 64 / 0 | 391.86 | 487.26 | 879.12 | 443.05 | 1600 / 137 |
| revisit / 1101 | adaptive | 64 / 0 | 407.82 | 438.98 | 846.80 | 398.62 | 1600 / 137 |
| revisit / 1101 | ntfs3 | — | 46.35 | 250.52 | 296.87 | 226.58 | 1536 / 65 |

Raw 8-row records each: [sparse pressure](s-layout-final-sparse-pressure.json),
[sparse revisit](s-layout-final-sparse-revisit.json),
[dense pressure](s-layout-final-dense-pressure.json),
[dense revisit](s-layout-final-dense-revisit.json). Sparse-pressure stock
write sectors are 1536 and 1512 KiB in individual trials; all other listed
write/flush totals are identical per case and mode. These are QEMU device
counters, not measured physical SSD workload or service guarantees.

### Exact structural improvements

* Pressure: S **14/64→46/64** (21.9%→71.9%), F 50→18. All remaining F
  fallback is native capacity, not relative capacity. Peak target native
  runs 31→95; the reserve stays at ≤3 native runs. 3400→2256 KiB
  (−33.65%), flushes **139 unchanged**. Both wide policies choose prefix
  for the fully separated trace, so the two have exactly the same work
  and route. Differences in elapsed time cannot be attributed to changed
  reserve choices here. Actual C epochs `[14,46,64]` legacy and
  `[32,46,64]` widened.
* Revisit: S **30/64→64/64** (46.9%→100%), F 34→0. 2840→1600 KiB
  (−43.66%), **only 4.17% more bytes than stock's 1536 KiB**, even for
  independent high-entropy NEW. Flush 141→137 vs stock 65; exact C epochs
  `[29,40,41,64]` legacy and `[32,64]` wide/adaptive. Adaptive selects
  **15 actual non-prefix intervals in every trial** (reserve VCNs
  4,8,…,60 at generations 2…16). Target native peak 71 wide-prefix→70
  adaptive, reserve peak 3→4; no data amplification difference between
  wide and adaptive. The native/relative bijection and both FILEs are
  independently rebuilt and exact, so this is not just a synthetic score.

### Elapsed time, paired ratios (not ratios of independent medians)

| trace / MFT | adaptive / legacy warm (individual; median) | adaptive / wide-prefix warm | adaptive / stock warm | adaptive / stock cold |
|---|---|---|---|---|
| pressure / 77 | 0.936,0.938; **0.937** | 0.938,0.994; 0.966 | 2.058,2.058; **2.058** | 2.918,2.800; 2.859 |
| pressure / 1101 | 0.937,0.771; **0.854** | 1.009,0.883; 0.946 | 2.422,1.849; **2.136** | 3.535,2.679; 3.107 |
| revisit / 77 | 0.956,0.995; **0.976** | 0.857,0.987; 0.922 | 1.634,1.647; **1.640** | 2.334,2.335; 2.334 |
| revisit / 1101 | 0.871,0.948; **0.909** | 0.905,0.897; 0.901 | 1.614,1.901; **1.758** | 2.581,3.139; 2.860 |

Adaptive/legacy paired sum-fsync medians 0.902/0.897 pressure,
0.964/0.906 revisit. All eight matched warm adaptive/legacy comparisons
are lower, by approximately 6.3%/14.6% and 2.4%/9.1% based on paired
medians. The width change does most of the deterministic storage saving.
Adaptive/wide revisit warm observations all favor adaptive, but there are
only two trials per density and no byte/flush difference; avoid deriving
causality or a universal speed claim from this small noisy TCG series.

**Still no ntfs3 timing parity:** adaptive pressure is about 49% / 47%
of stock warm throughput, revisit about 61% / 57%. In the all-S revisit
case byte amplification is essentially closed, yet the two stable
publication phases per decision remain. Cold mount/open still verifies
the entire selected DATA checksum vector and complete native census, which
stock does not impose under the same benchmark. Neither permissions nor
integrity can be equated merely because write byte counts are close.

## Multi-mount and partial EOF ordinary functional qualification

[Four complete native records](s-layout-functional-results.json), on the
same final module, adaptive mode 2, raw F enabled and late checkpoint.
84 pwrite / 82 fsync, 84 actual windows, 16 normal Road mounts including
clean no-edit Road reopens, four independent stock read-only reopens; all
four complete 128-MiB postimages exactly equal the independent model.

| case | S / F | peak target native runs | nonprefix | checkpoint epochs | whole test KiB / flush |
|---|---:|---:|---:|---|---:|
| mixed | 1 / 7 | 5 | 0 | 3, 4, 5, 8 | 440 / 36 |
| partial-EOF pressure, sparse | 34 / 0 | 67 | 0 | 17, 34 | 912 / 84 |
| partial-EOF pressure, dense | 34 / 0 | 67 | 0 | 17, 34 | 912 / 84 |
| wide, terminal partial EOF | 1 / 7 | 4 | 1 | 3, 4, 5, 8 | 8608 / 36 |

Both previous #62 pressure shapes had 17 S / 17 F; the wider layout now
accepts **all 34 S** in the same ordinary request trace. The functional
profiles perform full native logical readback after explicit clean cache
eviction, compare exact accepted SI timestamps and preserve the hidden
terminal physical suffix. Mixed and wide each have 15 witnessed affected
F-page refaults, including F after an RWM2 S decision and across clean
reopen. The wide case completes an actual **2047-page S transaction with
reserve VCN 1** instead of the prefix (the matched terminal separate
exchange is retained); this directly exercises nonprefix selection in the
large partial-EOF case, not just small aligned data. No crash tests or new
recovery claims. Functional whole-interval readback timing is not a
write-only benchmark and is not mixed with the timed matrix.

## Prior fixed format regression and final counts

A separate [normal raw/packed/stock closed-session regression](s-layout-packed-regression.json)
on the final module with `joint_s_layout=0`, one matched sparse repeated
64×16 KiB/fsync cycle per mode. Raw and packed complete native Road
postimages matched exactly, all three stock read-only reopens matched.
The prior physical results reproduced: raw 3888 KiB /137 flush, packed
3120 KiB /137 flush (all 64 packed decisions), stock 1536 KiB /65 flush.
This is separate from the high-entropy S timed matrix, not a 3rd trial of
its different workload. Shared parser changes did not regress those
ordinary verified #62 modes.

**Final totals:** 32 matched S timed cycles (2048 pwrite/fsync), 4 separate
functional volumes (84 pwrite /82 fsync), 3 prior-format regression cycles
(192 pwrite/fsync). **30 complete exact Road postimages, 39 independent
stock read-only reopens, 2324 pwrite /2322 fsync** on final kernel, separate
from the 4 development cycles. Five pure map tests passed. Main untouched;
experimental draft only, no interrupted-operation qualification.

## Remaining architecture boundary

The widened bound is still a finite design (96 native runs, 96 relative
spans per owner and 121 total, exact FILE room). Pressure reaches 95 live
target native runs. A further conservative expansion could exploit more
of the existing 121-span budget by using up to 120 spans per owner where
the complement fits, and a bounded native cache up to what the actual
1024-byte FILE and ≤4-KiB inode-cache allocation can support; real native
origin boundaries can split relative spans, so the native proof cap must
remain independent. That is a separate implementation and is not measured
here. Beyond this fixed wire body and single native FILE, native
ATTRIBUTE_LIST/extension records require new ownership/checkpoint proof,
not unbounded arrays. Even completely eliminating pressure fallback cannot
remove the observed 137 vs 65 flush gap: the revisit case already has no F
and remains slower. Group commit across independent writers may amortize
stable phases but cannot remove the two-phase dependency for this serial
fsync-each-call workload. A one-fence S publication under the current
selected-D invariant is not proved: D must not select incomplete DATA.
An alternative requires an explicit durable selection and predecessor
retention/recovery argument, or a genuine device atomic-persistence
contract, not just submitting both writes before a flush or counting FUA
as a free barrier. Do not silently roll back a possibly acknowledged
transaction or weaken the exact OLD/NEW fixed witness to chase parity.
