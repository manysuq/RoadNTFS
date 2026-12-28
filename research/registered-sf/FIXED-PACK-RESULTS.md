# Exact fixed WAL packing and late checkpoint: final ordinary results

## Scope and reproducibility

This is the bounded registered preallocated two-stream research profile on
fresh **128 MiB regular-file synthetic images**, not the main driver, real
media or interrupted-operation qualification. The kernel/toolchain was Arch
Linux 7.3.8 / Rust 1.100.1, pahole 1.32, Debian GCC 14.2.0 for the Road C
shim, GCC 16.2.1 for distro kernel and stock ntfs3, QEMU 10.0.13 TCG,
two virtual CPUs, virtio-blk cache=none. Every Road mode within each
matched series used exactly the same module. Kernel sources are in
public commit `bf54600cbc35efc4d2ebfb6f868612fb29b6514a` (tree
`90a4c73471723ac44753e6a983004f5912b679b7`); subsequent test-only changes
capture the native kernel accepted timestamp, not an assumed identical
nanosecond across separate guest runs. Final module SHA256
`c47a264229931829115955cfabd480d907d4fa2312fdab0c370fc37cc08e3ab7`,
[complete staged source hashes](pack-tested-sources.json). Stock module
SHA256 `a60e0cbc2451d776dd68ba785f37690edac80d84c9212c2a268547e8ff371c40`.
No host module loaded. Both new options remain opt-in. The 4 pure Rust
codec tests check all supported geometries, raw fallback, collision
exactness and canonical shape. See [protocol invariants](FIXED-PACK.md).

Final matched timed matrix: two rotations, each sparse/dense MFT, raw
pipeline, pack option and stock ntfs3, each 64 x 16 KiB pwrite + fsync
per call, identical byte-for-byte seed within each pair. A repeated NEW
profile and independent deterministic high-entropy NEW profile run the
same logical offsets, random native starting data, actual F4 routing, two
WAL fences and depth/close checkpoints. All 24 timed cycles passed native
readback, 16 exact full Road postimages matched the independent byte model.
All 24 stock readonly reopens checked both complete native streams and
EOF. Final drain/clean close is included, not hidden outside warm time.
Each mode's independently observed native SI timestamp is checked exactly
by the native image oracle. No elapsed time from the earlier developmental
module, earlier toolchain, or failed harness run is included below.

## Matched timings and physical I/O

Times in ms, two individual trials in each row summarized by their median.
Cold includes mount/open; warm includes final drain and close. Written
KiB = cold diskstats vda sectors/2. Flush counts are requests issued in
the measured synthetic block-device environment, not claimed hardware
latency. Stock and Road differ in their selected integrity contract.

| NEW | MFT | mode | mount/open | warm through close | cold | sum fsync | written KiB / flushes |
|---|---:|---|---:|---:|---:|---:|---:|
| repeated | 77 | raw | 273.30 | 409.06 | 682.36 | 365.31 | 3888 / 137 |
| repeated | 77 | pack | 299.40 | 415.01 | 714.41 | 375.42 | 3120 / 137 |
| repeated | 77 | ntfs3 | 46.99 | 229.98 | 276.97 | 207.50 | 1536 / 65 |
| repeated | 1101 | raw | 345.31 | 493.90 | 839.21 | 453.77 | 3888 / 137 |
| repeated | 1101 | pack | 368.10 | 485.67 | 853.77 | 446.72 | 3120 / 137 |
| repeated | 1101 | ntfs3 | 42.35 | 210.65 | 253.00 | 189.95 | 1536 / 65 |
| entropy | 77 | raw | 323.43 | 425.97 | 749.40 | 383.94 | 3888 / 137 |
| entropy | 77 | pack | 276.91 | 488.33 | 765.24 | 419.69 | 3888 / 137 |
| entropy | 77 | ntfs3 | 46.17 | 246.77 | 292.94 | 223.31 | 1536 / 65 |
| entropy | 1101 | raw | 373.26 | 521.26 | 894.52 | 477.81 | 3888 / 137 |
| entropy | 1101 | pack | 427.21 | 627.91 | 1055.12 | 579.86 | 3888 / 137 |
| entropy | 1101 | ntfs3 | 50.12 | 242.61 | 292.73 | 219.02 | 1536 / 65 |

Raw records: [repeat sparse](pack-repeat-sparse-small.json),
[repeat dense](pack-repeat-dense-small.json),
[entropy sparse](pack-entropy-sparse-small.json),
[entropy dense](pack-entropy-dense-small.json).

The repeated case selects 5 rather than 8 physical bank pages on all 256
packed F4 windows, **3888→3120 KiB (−19.75%)**, 137 flushes unchanged.
The high-entropy case falls back to the exact original 8-page kind-2
format on all 256 candidate windows, **zero byte or flush reduction**.
Both results include full exact physical OLD/NEW reconstruction and the
independent padded prefix/unused-tail oracle. The repeated candidate's
paired warm pack/raw is 0.939, 1.097 (median 1.018) for sparse and 0.928,
1.042 (median 0.985) for dense. Corresponding paired sum-fsync ratios
0.941, 1.124 and 0.924, 1.049. **No stable elapsed speed improvement**.
High entropy costs extra CPU and gives warm pack/raw medians 1.147 and
1.198 (individual ratios 1.138, 1.155 and 1.069, 1.326); sum-fsync
medians 1.092 and 1.207. Keeping the codec disabled by default is justified.

Paired repeated warm pack/stock 1.560, 2.115 (median **1.838**) and 2.362,
2.255 (median **2.308**), roughly 54% and 43% of stock throughput.
High-entropy pack/stock 1.944, 2.017 (median **1.980**) and 2.140,
3.050 (median **2.595**). Cold is also slower. Performance parity with
ntfs3 **not attained**; neither timing variability nor deterministic byte
savings justifies saying otherwise. The 2× monotonic-order durability
phases have not been removed.

## Mixed coverage, partial EOF and worker

[Four final complete functional records](pack-functional-results.json):
84 pwrite, 82 fsync, 84 actual windows, 16 normal Road mounts (including
clean no-edit Road reopens), four native stock readonly reopens; complete
128-MiB byte-exact postimages. Mixed profiles exercise overlaps, native
extent boundaries, the invisible terminal physical suffix, actual clean
page-cache eviction/refault of affected pages (15 each in mixed and wide;
68 each in both pressure shapes), packed and raw decisions including
2→2, and a real 2047-page S transaction. Each pressure shape actually
has 17 S plus 17 F4, with all F4 packing to 5 pages. All four route/census
and exact native SI/FILE/bitmap checks pass. Both pressure shapes reach C
at [14,17,24,26,33,34], with 14 prior HOME stability witnesses each.
[Worker record](pack-worker-results.json): four ordinary partial and
terminal writes, four observed timer drains, one exact complete Road
postimage and stock readonly reopen. The earlier ordinary functional run
had a stock guest kernel timer panic at boot before loading the module;
this was excluded from final counts and the entire ordinary case series
was restarted on fresh images. The first worker harness also rejected a
live accepted-timestamp observation before logging the actual nanoseconds;
the test-only harness now observes those native timestamps, verifies the
requested second/nanosecond precision and uses the exact accepted value
in the independent native model. The same final kernel passed the rerun.
Neither event was an injected fault or a qualifying crash recovery test.

## Matched late checkpoint, isolated from packing

Two ordinary matched 34-window pressure pairs, same final module and
identical starting seed within each pair, **packing disabled in both**.
Both variants have the identical 17 S / 17 F4 sequence, same native
logical data and layout counts, exact complete native FILE/SI/bitmap
and physical postimage, same four Road mount phases and independent
stock read-only native reopen. The earlier route drains F before merely
trying S; the late variant waits until the pure future FILE builder
succeeds before draining for a real S. Late route adds 14 documented
prior-HOME-stable witnesses and retains the actual S boundaries.

| MFT | C checkpoints early→late | write KiB early→late | flush early→late | sum fsync ms early→late |
|---|---:|---:|---:|---:|
| 77 | 20→6 | 1676→1564 | 120→92 | 298.31→246.93 |
| 1101 | 20→6 | 1676→1564 | 120→92 | 356.67→287.20 |

Raw records [sparse pressure](pack-late-1-pressure.json),
[dense pressure](pack-late-2-dense.json). Both pairs remove 28 flushes
(−23.33%) and 112 KiB (−6.68%) from the full four-phase normal test,
including clean close. Sum fsync −17.23% and −19.48%, respectively.
The large warm interval includes repeated full DATA/refault reads, so
it is not a clean write-only metric: sparse 47.14→39.24 seconds and
dense 40.20→42.14 seconds. This deterministic checkpoint/flush reduction
is specific to repeated native-capacity fallback, absent from the
pure-F4 stock throughput matrix; it is **not** a new stock write-parity
measurement. The actual late C epochs in each pair [14,17,24,26,33,34]
replace 20 original checkpoint epochs with no layout/route change.

**Final totals:** 24 timed cycles (1536 pwrite/fsync), 4 late-pair
volumes (136 pwrite/fsync), 4 functional volumes (84 pwrite / 82 fsync)
and 1 worker volume (4 pwrite/fsync). Across those distinct final runs:
**25 exact complete Road postimages, 33 independent stock readonly
reopens, 1760 pwrite / 1758 fsync**. All ordinary gates passed. No
interrupted-operation testing or qualification; the unclosed selected
fixed path still refuses mount. New wire path and late policy are
experimental opt-ins and should not be merged as production support.

## Next architectural boundary

The fixed path's **full exact OLD/NEW physical witness** cannot be replaced
with an old checksum alone. The values lost by native overwrite must be
retained byte-for-byte if that contract stays unchanged. Lossless packing
cannot make arbitrary independent OLD and NEW smaller in the worst case;
we measured that negative result. Submitting D before the bank is durable
would also invalidate the current selected-descriptor invariant. Replacing
one explicit flush with FUA is not automatically eliminating a durability
boundary: the device must still order the bank before selection, and this
study has no device atomic-write contract that can make independent bank
and descriptor publication indivisible. No such ordering relaxation is
implemented or claimed safe.

A more promising architecture for arbitrary bytes is already present in
capacity-first S: exact reserve ownership exchange keeps OLD in distinct
native storage and sends NEW once. Prior matched #60 small S wrote 1600
KiB vs about 1.5 MiB for stock, although S also took 137 flushes, and S's
native HOME can lag ACK under its existing different policy contract.
The current prefix-only reserve exchange repeatedly fragments native
mapping until the 32-run parser cap (and relative run and FILE byte-space
bounds) reject it. A separate concrete design should explore choosing
eligible reserve intervals that coalesce both future native runlists and
retain the checked complete relative bijection, then a proven wider
native FILE encoding where one FILE actually fits; beyond that, proper
native ATTRIBUTE_LIST ownership and extension-record transactions are
needed, not unchecked array enlargement. That would reduce fallback to
F and storage traffic for incompressible data without deleting OLD,
but alone cannot guarantee speed parity. Even favorable S keeps two
stable phases in the current selection protocol. A truly new publication
scheme would need a formal proof of the complete stable selection,
previous-state retention and recovery obligations before implementation;
never conflate fewer flush counters with equivalent durable semantics.

