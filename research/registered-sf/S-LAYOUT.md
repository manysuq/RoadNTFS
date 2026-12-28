# Wider checked native ownership exchange (research)

The preceding exact fixed pipeline still writes three physical DATA images
for an incompressible overwrite. The already-qualified S route leaves the
old selected clusters intact and writes NEW into an existing peer reserve;
its two durability phases and delayed native FILE checkpoint are unchanged.
The aim here is more S coverage, not deleting OLD, turning F into S without
its ownership proof, or claiming one-fence durability.

## Explicit bound and compatibility

* `joint_s_layout=0` is the prior RWM1 prefix-only format and 32-run limit.
* `joint_s_layout=1` enables the wider map and ordinary prefix exchange.
* `joint_s_layout=2` additionally chooses bounded alternative reserve intervals.

An opted-in non-initial map uses `RWM2`. The 496-byte body, 16-byte SI tail,
H/D/C page layout and replicated publication stay intact; **both owners
have at most 96 relative spans, and their sum at most 121**. This follows
exactly from `(496-12)/4`: all entries fit wholly before SI. No zero-length,
cross-origin, overlapping, noncanonical adjacent, duplicate or unowned
coordinate; unused bytes must be zero. Legacy RWM1 stays capped at 32 per
owner, and its prefix relation is unchanged. The all-zero coordinate map
still denotes the initial ownership; when the exact exchange returns there,
canonical encoding returns to zero. A predecessor RWM2 and a non-initial
RWM1 successor is not a valid S transition. Older modules reject RWM2; the
new module also requires explicit opt-in to select it. No enrollment shape,
original native origin cap, or original bystander census is enlarged.

Native FILE is still a **single plain unnamed DATA attribute** within the
original admitted FILE record, not an attribute list or unbounded extent
map. The planner independently derives both exact available pair-array
lengths from the immutable, USA-checked original FILEs, their real END
trailers and only the contiguous zero slack after END. A candidate's
canonical mapping-pair sizes must fit both, as well as an explicit
96-native-run bound. The normal FILE constructor still repeats exact checks
(including actual used-space and original unknown-tail preservation) and
reparses each newly generated FILE through the normal native parser. Its
96-run scratch is caller-owned fixed-size aligned storage, not a widened
kernel stack type. Only the single enrolled target inode starts with the
larger 96-run cache allocation; the full future parser is created before
publication and its byte size is checked against the pinned inode. Normal
read-only/general-purpose cache growth, the original 32-run stack type,
original basis, native bitmap/alias checks, and full census are unchanged.
The independent C affine proof checks every maximal target run, exact
physical start, whole run length and full coverage at the same bound.

## Exact reserve exchange and candidate selection

Let T and Q be the validated target/reserve lists of original owner/VCN
codes, jointly a bijection of the two immutable native streams. A write to
contiguous interval T[s..s+n) exchanges the full pages with a predecessor
reserve interval Q[q..q+full). For matched partial EOF, `full=n-1` only
when the request includes the terminal target page; in that case its
terminal block separately swaps with the terminal reserve block. Otherwise
`full=n`. No full page may select either partial terminal physical block.
All interval arithmetic is bounded by the usable reserve length. The
reserve slices on both sides, and target slices outside the changed range,
remain exactly equal. Slicing and exchanging equally sized disjoint pieces
preserves the complete bijection. In particular every NEW destination was
in the PREDECESSOR reserve and no predecessor target page can be touched.
The old target physical bytes simply become reserve ownership, not a
copied WAL image. The original complete physical suffix preservation at
partial EOF remains unchanged.

Recovery/clean selection does not trust a planner hint or supplied LBA.
The exact old/new mask relation identifies the unique changed contiguous
target interval. For RWM2 it derives the unique former reserve VCN from
its new first full-page coordinate (terminal-only canonical q=0). It then
reconstructs the ENTIRE expected target/reserve exchange and demands exact
map equality, including every untouched complement. RWM1's relation still
uses q=0. Both masks must already pass canonical bounded validation.
No on-disk q or new physical address is added.

The optional mode-2 planner uses at most seven choices: prefix, far end of
usable reserve, the reserve VCN of the original target coordinate if still
there, candidates where new target could join the native left/right
neighbor (or separately swapped terminal), and candidates where old target
could join the native reserve neighbor on either side. Each is a checked
predecessor reserve VCN, inferred from the independently composed native
basis, not a permission from a physical guess. Candidate with bad bound,
relative capacity or exact native capacity cannot be chosen. Score compares
complete native run counts of both owners, then max count, target count,
actual encoded bytes, total relative spans and q; the selected choice has
its entire relation checked again. The predecessor, candidate and complete
replay maps use an explicit fixed 3072-byte zeroed caller-owned aligned
workspace in `typed_work`, with a Rust compile-time size bound. The planner
never retains these references after its synchronous call. The final object
code subtracts 1608 bytes of stack in `plan_interval` (initial draft 4808),
200 in the FFI entry (initial 3048), 248 in its separate closure and 56 in
the in-place exchange helper (initial 840); these are function-frame
observations, not a whole-kernel stack proof. Mode 1 keeps only the prefix to isolate
capacity versus planning effects. A planner is not an exhaustive optimizer:
there may be eligible ranges outside the finite candidate set, and no new
allocation/relocation is attempted to make them fit. If no candidate fits,
return only the qualified relative/native capacity refusal and let the
existing small F fallback policy decide; unexpected malformed pinned FILE
or invalid map is a hard refusal. No native writes, admission, parser
publication or reserve mutation occur during choice. Full live native
admission and prior F-to-S checkpoint still occur before actual S DATA.

Native-run expansion is not NTFS extension-record support. After 96 native
runs, 96 per owner or 121 total relative runs, actual FILE zero space, or
none of the finite choices fitting, this implementation still refuses or
falls back. A scattered workload can necessarily fragment target ownership
regardless of reserve choice. The true two-fence boundary remains: S DATA
complete and durable before stable replicated D selects it, then the same
native HOME/C/H and dirty guard rules. No interrupted-operation testing or
qualification; existing unclosed F refusal is unchanged. Do not equate
ordinary byte-exact tests with crash safety, and do not infer stock parity
merely from bytes or coverage.

## Planned ordinary validation

Literal Python pagewise independent model of each candidate exchange, both
real native FILE encodings, exact relative wire, route, chosen slot, whole
image, native SI, both stream digests and bitmap; compare legacy prefix,
wider prefix, coalescing selector, and stock ntfs3 in the same module and
same starting regular-file synthetic images. Use both MFT sizes and two
small synchronous high-entropy patterns: widely separated writes stressing
native/relative capacity, and mixed adjacent, separated, revisited writes.
Include the final native checkpoint/close in warm and cold timing; stock
read-only reopens after each complete run. Independently validate canonical
relation on multiple geometry windows, tail, non-prefix and oversized
counts. Exercise mixed partial EOF, real wide 2047-page S and capacity
pressure through the existing ordinary multi-mount functional harness.
No real disks or abnormal shutdown experiments. Retain all measured
individual timings and quantify the remaining barriers and fallback.
