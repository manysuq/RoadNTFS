# Wide32 separate capacity experiment

Explicit incompatible wide32 epoch binary; `experimental_redo_epoch_wide32`
required along with `experimental_redo_async[_init],experimental_redo_epoch`.
Old narrow v2/v3 redo admission refused in this branch, ordinary default and
legacy undo paths unchanged. New magic RNTFSW32/RNTFRW32/RNTFCW32. Exact zero
1090-block contiguous anchor 4,464,640 bytes vs old 274-block 1,122,304.
No format conversion/migration or native LogFile claim. Legacy ordinary
native handoff after clean private drain unchanged.

Physical ring grows 8→32, *not group width*: maximal group8, tickets16, histogram9,
vector ABI and 264 page multi-BIO workspace unchanged. Live cache4MiB and immutable
snapshot4MiB, old each1MiB; +6MiB separate fixed cache allocation, +larger state
and bounded final-home target array1024 (old256). State/snapshot allocated
kvzalloc with explicit64KiB each cap, never large kernel stack. Exact checked
cert directory scan uses small 32 member-count + CRC fingerprint arrays and
rereads exact cert before all descriptor/data checks; read EIO/changed fingerprint
refuses prior to replay. Whole group retirement, exact per-member mapping,
cache coherence, same two durable publication edges, HOME flush and durable
retirement before reuse; unconditional non-init warm-tail guard inherited.
Background checkpoint threshold16 vs4, same100ms maximum-age trigger (not
real-time guarantee), overlap worker and coalescing unchanged.

## Correctness evidence

Normal SHA256 `526d188d979e201468b0cf305cd07a9de91f7b9d7b048bb6a1cc9c8d07f05e05`,
Kbuild no warnings, 152/152 pure +2 historical ignored (`tmp/wide-model.log`).
Generalized existing ring tests to 32 slots, retained exact EPOCH_MAX8 fault
coverage and 264-block vector wrap. New four complete epochs32 pending model,
immutable16 prefix with live16 suffix; full admission fails before IO until tail;
33 snapshot HOME/tail persistence cuts recover exact latest group, wrap through
absolute48; second certificate read EIO/changed fingerprint pre-home refusal.

Private native-prepared seeds `tmp/redo-wide-seeds-nu5myyau/seeds.json`,
only original verified zero private anchor replaced by exact 1090-block zero
anchor in disposable native guest; file sizes, ordinary file MFT identities,
physical plans and full data unchanged (1-run, 32-run, 32-run+second file).
Exact contiguous new anchor and checksums recorded. Normal actual
`tmp/redo-wide-normal-suite-sm_eo5aq` PASS: explicit option/old geometry refusal,
128 small same owner peak24, 64 wide8 peak16, 128 cross-owner peak16; overlap
control/singleton exact; native independently verifies all and raw unrelated
bytes unchanged. Actual vector payload/CRC counters checked.

Separate delayed correctness-only SHA256
`29a18b027d5038840766d6c51f5ab8972e2d65a68bb2846eb4a340ffff3c3b13`;
`tmp/redo-wide-delayed-suite-9drfleqr`, `tmp/wide-delayed-suite.log` and
`tmp/wide-delayed-resume.log`. Actual standard single/cross-owner eight-member
ACK cuts old HOME, exact v3-wide certificates; payload and marker selected
WRITE faults OLD, actual postflush FF−5 complete unacked group NEW, HOME/tail
selected WRITE faults after ACK replay exact. Full-ring: distinct four full
8-member epochs (32 ACKs), only four exact certs and 32 postimages, cut with
all raw HOME OLD, native recovery latest exact. Fifth 8-member epoch waits
for durable whole prefix, clean case peak32/40 exact original ACKs; worker
EIO case all32 prior ACKs, fifth waits then all8 EIO and latched fences. Because
100ms first-pending timer captures earlier in artificial delay module, raw
worker error shows seven exact HOME blocks from earlier committed epoch1 and
one OLD, all prior32 certs replay newest epoch4 exact. Initial oracle assumed
epoch2 and correctly stopped; retained same module/image, refined check to one
consistent actual earlier certified epoch and seven changed blocks, resumed
missing native replay only. Normal module rebuilt byte-identical; all test
markers absent. No timing claims from delayed module.

## Performance plan

`scripts/wide-compare-bench.py` randomly interleaves narrow/tailguard v3 queue
vector module vs wide32 vector, plus native controls on BOTH corresponding
seed geometries. Same exact guest source hash, logical workloads, original
O_DSYNC pwrite+fsync+syncfs, fixed same physical ordinary plans, first/warm,
16 repeated rounds plus writer close/unmount final drain, native RO exact.
Wide anchor resource/geometry and trigger differ explicitly: this is a capacity
architecture experiment, not equal overhead claim. Both actual native controls
are included. Retain raw per-run logs, all timing outliers and counters.

## Matched performance result (normal modules only)

Identical guest benchmark source SHA `a3a6dd7c0d15c25414e29aa569d9a831cf16395e485e72161141207f48a8061c`,
normal wide SHA526d188d..., normal narrow/tailguard SHA2b3b1a69..., pinned
QEMU CPU8–9 for all samples. All 96 original +16 replacement independently
native/raw exact, no timing result filtered based on value. Initial round1
may have overlapped another agent's small source-only write at launch; the
*entire* randomized 16-sample round is diagnostic and retained, replaced by
one separately repeated exact randomized16 round after all other writes ended.
Qualified96 contains original rounds2–6 plus repeat round1; all original data
and raw guest logs preserved. Qualified CSV `tmp/wide-compare-qualified96.csv`
SHA256 `70fb34e1bdaf4ef2f8351528a348e361a5c9a94662c71c6588d8d9adca8e6505`.
Original `tmp/wide-compare-suite-vqwmtt7h/matrix.csv` SHA a9b73f75...;
replacement `tmp/wide-compare-suite-vovo3h5w/matrix.csv` SHA e8b567a7...;
full statistics `tmp/wide-compare-qualified96-summary.txt`.

| Physical runs / workload | Narrow sustained ms | Wide sustained ms | Native narrow ms | Native wide ms | Paired wide/narrow (wins/6) | Paired wide/native-wide |
|---|---:|---:|---:|---:|---:|---:|
| 1 / 8×4K |224.520|197.465|164.436|167.202|0.893 (6)|1.173|
| 32 / 8×4K |226.193|203.967|166.552|170.822|0.899 (6)|1.199|
| 1 / 8×16K |260.104|244.230|176.303|176.490|0.957 (4)|1.367|
| 32 / 8×16K |261.808|249.747|193.401|191.756|0.948 (5)|1.302|

Small actual sustained flush I/Os median70.5/72→50/52, write sectors
3356/3360→2764/2768, final home merge omitted72 blocks across18 total rounds;
wide8 flush67/68→55/54, write sectors9484/9480→7524/7596, omitted288.
Small sustained per-ACK p95 13.649/13.945→9.769/9.679 ms; wide8
16.199/15.172→14.629/13.891. Warm wall improvement not clear for small,
wide8 paired0.888/0.886. No static claim native parity. Actual plausible
capacity architecture win, primarily small sustained (~10–11%), modest wide8,
with explicitly larger anchor/cache and altered threshold. Same ordinary
file physical plans, separate native controls for both anchor geometries;
paired native-wide/native-narrow sustained0.994/1.024 small and0.978/1.006
wide8 (close). Synthetic deterministic patterned data is highly compressible;
host Btrfs compression/VM backend may influence wall latency, guest sectors
are not physical-media writes. Entropy control planned separately. Native
in-place ordinary overwrite lacks private whole-group crash atomicity;
matched O_DSYNC and fences/final drain, but native guarantee is not identical.
