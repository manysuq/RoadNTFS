# Actual synthetic worker/group matrix (9fe0898)

36/36 runs PASS, 6 randomized rounds, 512 full 64KiB calls per
sample, disjoint varied-byte home blocks, identical opaque owner/seq,
1/2/4 caller threads. Same strict two-phase commit, actual worker
batch trigger 4 / 50ms, final drain and joined shutdown included.
All raw homes/sentinels independently exact, per-run quantiles
(not raw traces). Btrfs compress=zstd:3; varied byte content, no
physical media bandwidth or native NTFS claim.

| Callers | Mode | Median elapsed ms (range) | ACK p50/p95/p99 ms | Actual groups | Flush calls |
|---:|---|---:|---:|---:|---:|
|1|direct|4702.20 (3226–5777)|6.023/38.606/55.538|0|1088–1090|
|1|group|4463.56 (3190–5808)|6.035/37.993/55.696|0|1088–1092|
|2|direct|5760.52 (3240–5804)|6.036/70.737/103.644|0|1088–1090|
|2|group|3640.16 (2465–5043)|7.559/49.819/101.842|169–170|794–808|
|4|direct|4038.09 (3264–5794)|6.034/43.925/429.082|0|1088–1090|
|4|group|2086.25 (2032–4559)|14.279/19.980/21.660|255|636–648|

Ratios of median elapsed 1.05x,1.58x,1.94x; paired wins 3/6,4/6,5/6.
Independent peer verified paired median ratios 1.000,1.729,1.605 and
all actual counts. No robust singleton gain; four callers much better
throughput/tail, p50 deliberately higher due to FIFO waiting. Direct
batch trigger not hard cap: worker often checkpointed 16 records after
writer mutex monopolization; 32–33 checkpoints vs group4t 61–67 despite
same configured trigger. Actual counts reflect this, not forced equal
checkpoint cadence. All commits still have two durable phases, all
checkpoint publications have both phases. No artificial rendezvous.
Pure model/regular-file work now ended at user's request, proceed to
separate actual kernel integration.

CSV SHA256 0433ad26885220c32fc00a274a432130ed95b1fd876aec6d52b4559116b409b5.
Executable retained tmp/binaries/worker-bench-bitwise-crc SHA256
7274870b85ff718897f7c1fc403f4ab8013c55a38939bb3a45a7ca825754e203.
