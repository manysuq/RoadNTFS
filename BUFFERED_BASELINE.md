# Actual ordinary O_RDWR baseline (before pagecache implementation)

Exact hardened v1 normal module SHA256
`231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632`,
source parent c8f827ec5df89f9ea1611b6c6eee3f47128ce36a, independent
no-hardlink checkout. Baseline harness 66edfc3.

Ordinary O_RDWR verified using F_GETFL (no O_DSYNC/O_SYNC/O_DIRECT/O_APPEND),
128 long calls per caller, one thread setup per phase, no per-call fence;
FIRST/WARM one set with exact readback on initially warmed fixture, long
persistent caller loop, then separately measured explicit `fsync` per owner
and close/umount. Same deterministic high-entropy payloads, pinned geometry
1/32 native runs, final full exact native readback and independent raw
verification. This is a comparison of the same syscall API, NOT equal
per-call durable ACK: existing strict mode commits every ordinary call;
native returns buffered acceptance. Final fsync/drain explicit both modes.

Diagnostic smoke4/4 `tmp/packed-buffered-bench-suite-_kn45f03/matrix.csv`.
Qualified 36/36 exact three randomized rounds × two layouts × three
workloads × two modes, no excluded row, `tmp/packed-buffered-bench-suite-misnysw8/matrix.csv`
SHA `3a9b26186a9eebe5e8af6aea0879abd47d7b9381c48774842a6bda1ef85109e1`,
log `tmp/buffered-baseline-qualified36.log`. All seed and module identities
unchanged. Peer prior small tool exited before benchmark log creation.

Median ms per phase, p95 per syscall. `small` 8×4KiB lanes in one 128KiB
file, `multi` 8×4KiB across two existing 128KiB files, `serial` 128KiB
per call, repeated hot overwrite. Long accepted bytes respectively
4MiB/4MiB/16MiB; not a unique-byte sequential physical-media benchmark.

| Work | runs | Mode | FIRST | WARM | Long syscall wall | Final fsync | Drain | Total incl fsync/drain | p95 | guest FF | durable epochs incl first/warm |
|--|--:|--|--:|--:|--:|--:|--:|--:|--:|--:|--:|
|small|1|strict|53.952|45.096|6403.983|.398|14.233|6418.797|97.301|2220|1040|
|small|1|native|12.466|1.679|8.288|9.597|7.042|25.556|.013|2|0|
|small|32|strict|51.870|46.209|8924.277|.398|15.904|8939.346|97.740|2232|1040|
|small|32|native|12.147|1.674|7.956|10.107|6.667|25.071|.015|2|0|
|serial|1|strict|18.203|6.220|892.591|.340|16.362|909.463|9.688|300|130|
|serial|1|native|5.703|.617|7.597|9.136|7.024|23.960|.087|2|0|
|serial|32|strict|18.103|6.226|863.122|.461|17.589|880.555|9.527|300|130|
|serial|32|native|5.921|.613|10.900|11.180|6.652|28.884|.138|2|0|
|multi|1|strict|55.424|47.770|6513.218|.563|13.807|6529.511|107.161|2242|1040|
|multi|1|native|12.436|1.718|8.852|12.266|7.297|28.656|.014|3|0|
|multi|32|strict|57.553|47.290|6520.178|.458|14.102|6534.738|105.390|2238|1040|
|multi|32|native|10.698|1.955|6.275|12.209|6.865|25.391|.011|3|0|

The order-of-magnitude gap is from real semantics, not an unexplained CPU
problem. Existing strict control deliberately has no per-call opt-out and
group eligibility requires O_DSYNC/O_SYNC; ordinary flags still commit all
1040/130 independent epochs. Native coalesces volatile same-range bytes.
This evidence motivates separate explicit buffered pagecache/writeback,
not weakening the strict mode. Under buffered policy ordinary ACK means
visible accepted bytes, not persistence; successful fsync/O_DSYNC requires
all included dirty writeback units durably committed, final unmount drains
HOME. Each durable epoch remains old-or-new, but no ordinary unfenced
syscall atomicity assertion. No benchmark or correctness claim for new
mode until its actual guest tests.
