# Matched standalone checkpoint-policy matrix

48/48 samples pass all independent whole-home readback and counter checks.
Six randomized rounds, 512 transactions × 16 full 4 KiB images (64 KiB)
per sample; same 16-slot layout, same two-flush commit, same final durable
retirement. No async worker in this comparison. Both policies acknowledge
durable commit then invoke their selected synchronous checkpoint at the
configured threshold. Timing includes prior checkpoint cost in inter-ACK
interval and all final drain in total. Commit-only measurement is separate.
Full per-run quantiles, not raw per-call traces, in checkpoint-policy-matrix.csv.

Native host Btrfs, compress=zstd:3, all log/home blocks preinitialized
outside timing, deterministic highly compressible 4 KiB filled bytes.
Strong temporal jitter (all samples retained); throughput is logical
MiB/s, not physical media bandwidth or kernel NTFS performance.
Actual fsync-equivalent file sync_all calls only, no NTFS mount, no native
comparison, no actual hardware power-loss test.

Median elapsed ms (range), speedup vs every-transaction checkpoint,
median per-run commit p50 and inter-ACK p95/p99 (ms):

| Workload | Batch | Elapsed ms | Range | Speedup | Commit p50 | IACK p95 | IACK p99 | Flush calls | Writes (4KiB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| disjoint | 1 | 8001.39 | 5455–9674 | 1.00 | 6.220 | 12.488 | 169.605 | 2048 | 17920 |
| disjoint | 4 | 3774.86 | 3684–4030 | 2.12 | 6.186 | 11.768 | 11.878 | 1280 | 17536 |
| disjoint | 8 | 5996.12 | 3523–6081 | 1.33 | 6.271 | 65.145 | 99.894 | 1152 | 17472 |
| disjoint | 16 | 4617.91 | 3357–5987 | 1.73 | 6.367 | 37.930 | 55.606 | 1088 | 17440 |
| hot | 1 | 8025.72 | 5485–8148 | 1.00 | 6.252 | 12.837 | 166.774 | 2048 | 17920 |
| hot | 4 | 3769.55 | 3696–6139 | 2.13 | 6.143 | 11.143 | 11.426 | 1280 | 11392 |
| hot | 8 | 5875.37 | 3399–6064 | 1.37 | 6.230 | 47.750 | 102.270 | 1152 | 10304 |
| hot | 16 | 3266.37 | 3247–5778 | 2.46 | 6.228 | 10.631 | 11.088 | 1088 | 9760 |

Batch4 is the most robust measured policy across both patterns in this
particular matrix; batch8 has much worse tail than batch4, batch16 hot is
faster but disjoint is noisy. Do not select largest batch automatically or
generalize. Exactly 2 * commits + 2 * ceil(commits/batch) durable barrier
calls preserved, including final drain; fewer checkpoint publications and
coalesced repeated targets explain count reduction. This is not a change
to per-request durability or native ntfs3 parity. Future comparison should
use varied-byte content and actual matched driver/guest environment only
when explicitly permitted, plus real async queue admission/service times.

Benchmark source src/bin/redo_bench.rs. CSV SHA256
fd18d26d7d1d37ff9ce48b230a73b3b7450cc02ebda59aa64288fca1b46a70b0.
Exact executable retained tmp/binaries/checkpoint-policy-bench SHA256
0d979962ce2b2da12587295c36c0d28e50fdcddb1e6c4607b36c846cd7aae155.
