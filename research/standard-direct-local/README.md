# Direct Standard: exact selected native duplicate locator

Follow-up to #85's measured dense preparation bottleneck. Retain the complete
initial current authority, an immutable locator from full native tree proof,
all exact live current comparisons and checked dirty/flush lifecycle. Local
candidate is restricted to the already admitted FILE SI/FILENAME fields and
selected external I30 duplicate, fresh current USA and exact successor byte
proof. Full old tree preparation + successor re-admission will shadow every
candidate during ordinary synthetic qualification. No crash qualification.

## Pure and actual full-shadow qualification checkpoint

14/14 unit regressions including explicit resident-I30 refusal. Standalone
pure trace on independent actual generated native sparse/dense fixtures
compares both byte-complete local candidates against the old full
next + independent successor admission and separate Python full
native byte oracle: 466,944/466,944 bytes across two successive
revisions. Static incompatible declared root, shortened index list,
changed LCN, wrong owner sequence, UpCase, selected and nonselected
page values refused. Canonical declared previous FILE+INDX tags
65534→1 in both algorithms; no storage fault simulation. Generated
128 MiB source images unchanged; exact native data readback.

Actual kernel Linux 7.3.8-arch1-1/Rust 1.100.1, QEMU 10.0.13 TCG.
Module built from 5edc9b4, SHA256
4b83cdf1cd79adbda66dec49dfc86926bb1d9a73aeb7f2aafe45be9d0dc9b406.
One ordinary 64×16 KiB shadow write run on each fresh sparse/dense
synthetic regular file, 128 local candidate pairs independently exact
compared BEFORE DATA and metadata submission against #85 full tree
prepare and full successor re-admission. Every actual current cohort
byte compared the same as #85, all checked dirty/fence and native
full image, stock RO and Direct clean reopen comparisons pass. Actual
locator coordinates independently enumerated from full native tree:
sparse selected node0 LCN4101 duplicate offset2544; dense node51
LCN22577 offset2024; SI offset88, FILE_NAME duplicate offset160,
both selected index ranges cross a sector trailer. Locator only 88B,
initial full current binding ~1.8ms sparse and ~21.1ms dense.

| profile | local prepare 64 ms | full shadow 64 ms | exact full-candidate comparisons |
|---|---:|---:|---:|
| sparse | 27.97 | 109.81 | 64 |
| dense | 39.77 | 2395.51 | 64 |

Literal full shadow remains test-only, not the fast timing arm.
Both complete 128 MiB native postimages matched independent oracle,
132 metadata group writes and 66 checked flushes each, clean guard
USA 2→4, unchanged control/log, native stock readback and exact
Direct clean reopen. Pure and shadow raw results saved.


## Matched performance and complete-state qualification

Four matched ordinary three-arm cohorts (2 sparse, 2 dense), twelve
separate regular 128 MiB synthetic images from identical seed within
each cohort, order rotated. 64 serial aligned high-entropy 16 KiB
pwrite+fsync each. #85 baseline module SHA256
814bd7e7b17e21b330f03b7de3eb70fc4b148f324813dbd76f8f2af01637ed26,
same #86 actual local module above, no shadow in timing arm, stock
ntfs3 module SHA256 a60e0cbc2451d776dd68ba785f37690edac80d84c9212c2a268547e8ff371c40.
Both writer arms exact independent whole native postimages and every
native effect, both clean Direct reopen with no metadata mutation and
independent stock RO reopen. Stock DATA/reserve/bitmap exact, actual
SI mtime/ctime, own FILE_NAME and I30 duplicates/canonical DATA
sizes/allocation/flags exactly same semantics as both Road arms,
per-arm live observed fstat timestamps, birth/atime unchanged.
No frozen timestamps, no altered native effect to inflate speed.
Stock writes fewer bytes on some runs (real update frequency); report
the actual numbers. Same workload, not identical wall clock times.

| profile/trial | sum fsync ms old → local / stock | warm ms old → local / stock | cold ms old → local / stock | prepare ms old → local | KiB written old/local/stock |
|---|---:|---:|---:|---:|---:|
| sparse/1 | 368.14 → 304.22 / 41.11 | 398.16 → 328.95 / 59.48 | 683.10 → 647.28 / 91.05 | 120.75 → 76.59 | 1552/1552/1344 |
| sparse/2 | 345.09 → 288.17 / 45.07 | 370.30 → 313.96 / 64.73 | 650.80 → 621.82 / 101.09 | 116.56 → 31.21 | 1552/1552/1376 |
| dense/1 | 2767.06 → 377.43 / 57.92 | 2801.89 → 405.67 / 77.59 | 3235.05 → 937.02 / 111.29 | 2410.27 → 42.38 | 1552/1552/1480 |
| dense/2 | 2864.21 → 366.81 / 51.21 | 2898.89 → 393.60 / 68.93 | 3413.78 → 855.04 / 100.01 | 2466.69 → 40.20 | 1552/1552/1400 |

Every Road and local trial: exactly 66 checked flushes, 132 native
metadata group writes and 256 DATA pages (1552 KiB total), 65 full
current-cohort preflights (including normal close), identical complete
payload/page counts and current native mapping, no fallback comparison
hits in these fixtures and no metadata errors. Stock 65 flushes.
All four local timing runs use the new path for 64 candidate calls,
0 full-tree shadow calls; measured cold includes the new one-time
full locator binding. 256 exact local native writer transactions
and full images here, independent of the 128 full tree-shadow cases.

The main dense bottleneck is removed: exact selected candidate work
2.41–2.47s → ~40ms, total dense fsync about 7–8× faster. Sparse
improvement is smaller but both pairs improve. No parity vs stock:
remaining complete live compare is a significant cost, as are checked
native metadata publication and duplicated original #74 live canonical
census/control checks. Do NOT infer that mount alone prevents external
raw writers. One potential further large optimization is an explicitly
verified canonical projection at initial/reopen: prove full direct
current expected cohort's MFT/bitmap + seed substitutions matches
the exact original #74 canonical census witness and controls. Future
full byte equality of the complete direct live plan plus exact
allowed target/guard/index transitions preserves that projection.
The original #74 duplicate read/decode can only be subsumed after
this proof and old check shadow, not dropped based on stale state
or omitted live bytes. This branch does not yet change those checks.

Actual own stack frame allocations on the kernel local candidate:
FFI 120 B, prepare_local_pair 680 B, next_local_in 2984 B,
locator_target 2728 B, locator_entry 1128 B (excluding pushes and
nested call frames). The per-write recursive call chain no longer
includes the old full tree walk. This is measured configuration only,
not blanket kernel stack maximum proof.


## Continued native writes with re-bound locator after clean reopen

Both sparse and dense on the same actual module with full shadow
enabled: one ordinary 16 KiB pwrite+fsync/clean unmount, independent
complete native image and native stock readback; reopen the already
modified clean image with the same original independent pins, perform
another ordinary 16 KiB write at a different location, normal checked
fsync/close. Locator is re-derived by full current tree proof on
the actual updated image each mount, never recovered from stale
disk locator state. Exactly four more local/full candidate pair
comparisons, all exact, guard native USA 2→4→6, exact subsequent
FILE/INDX generations against independent full raw model, current
live bytes all compared. Stock native readback and Direct clean reopen
again pass and do not modify any bytes. See second-session-results.json.

Final ordinary qualification: 128 full-shadow transactions in sparse
and dense 64-write runs plus four in two-session check; 256 further
fast local transactions and 256 #85 baseline transactions in matched
pairs, 256 matched stock transactions. All native effects exact for
the restricted registered allocated file. No crash qualification,
no arbitrary volume/namespace/metadata support and no claim of stock
speed parity. Existing modes, production default and main unchanged.

Reproduction: stage.py --out a fresh module source folder; build
using the matching kernel SDK as specified in #83/#85. The prior
writer test.py accepts --module new module, --baseline original #85
module, --modes baseline local ntfs3 --density sparse dense --calls 64
--trials 2. Run --modes shadow --calls 64 for full independent candidate
shadow, and --modes shadow --calls 1 --second-session for actual
continued writes. All harness inputs are generated regular synthetic
files and all writes occur only within isolated ordinary QEMU tests.

