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
