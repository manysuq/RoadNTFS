# Optional large-folio enhancement (readperf-explore)

Code commit `45d5983` on top of validated `97517ff` readperf branch.
Only immutable RO nonresident mappings opt in to order 0..4 page-cache folios
(64 KiB on 4 KiB systems); resident and any writable/journal mapping keep
order 0. Eligibility is based on mapping capability, not file size. The
existing direct mapper checks complete folio geometry; crossing runs/holes/
initialized EOF fall back to the checked fill path, which already handles
the full folio length. No host configuration or kernel modifications.

Guest `make readstress` now additionally maps 4 MiB sequentially populated
data and inspects guest /proc/self/pagemap and /proc/kpageflags. It observed
**960/1024 actual compound pages** (KPF_COMPOUND_HEAD/TAIL), with exact
content. This is not just setting a nominal feature bit.

Final full `make test` (12/12 parser + RO smoke), `make rw-test` (including
first/mid-operation fault and raw image proof), `make readstress` (four QEMU
cases including actual persistent and transient READ and MFT READ failures,
six repeated guest load/unload cycles with concurrent readers) PASS.
Three independent matched `make bench` runs, 180 total final samples with
identical fixture checksums, all attached RO hashes unchanged; no panic or
kernel warning. Initial probe and all final samples retained (240 total in
CSV). No native hardware measurements or KASAN/lockdep claims.

## Median of 9 samples, final committed order-4 mapping (ms)

| Workload | Cache | Rust | Stock ntfs3 | native/Rust |
|---|---|---:|---:|---:|
| Sequential 64 MiB | cold | 42.086 | 84.028 | 2.00× |
| Sequential 64 MiB | warm | 18.398 | 19.953 | 1.08× |
| Random 4KiB×2048 | cold | 318.820 | 320.342 | 1.00× |
| Random 4KiB×2048 | warm | 4.245 | 4.297 | 1.01× |
| List 180×10 | cold | 4.028 | 14.056 | 3.49× |
| List 180×10 | warm | 0.646 | 2.842 | 4.40× |
| stat180 | cold | 8.628 | 8.307 | 0.96× |
| stat180 | warm | 0.892 | 0.806 | 0.90× |
| Small files 180 | cold | 13.288 | 17.641 | 1.33× |
| Small files 180 | warm | 1.741 | 1.571 | 0.90× |

As always QEMU TCG, same two drivers in guest, 2vCPU/768 MiB, CPU6–7, cold
guest drop_caches (not physical cold), all correctness checks and actual
hashes, no outliers excluded. The biggest change is cold sequential
throughput (~1521 vs ~762 MiB/s in this virtual workload) and reduced
page-cache overhead in warm sequential. Cold stat noise near parity; warm
stat/small work remain slightly slower than stock. See `results/largefolio/`.
A parent integration containing compression should ensure its compressed
mapping full-folio fallback and scratch cache support large folios or
explicitly keep compressed files at order zero until separately tested.
