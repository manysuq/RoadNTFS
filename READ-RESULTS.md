# Final independent ordinary read performance results

Selected source commit **c730ad5** in this `rust-ntfs-kernel-readparse` checkout
(branch `readparse`); subsequent summary commit changes evidence/test tooling,
not filesystem source. Built module SHA256:
`9c8b4b65b4988ebb0e47aa99608df49d8f637420a1eee229eedea7098378dd26`.
This branch descends from the last shared verified base **0488c08**, including
its earlier direct asynchronous BIO page-cache reads, large folios, immutable
I30 snapshots, packed cache, Unicode, sparse/fragmented/compressed mapping
support and bounded experimental write paths. It is not a merge into main and
it does not include subsequent independent main write work.

## Included improvements and evidence

| Source/evidence commits | Change | Actual result |
|---|---|---|
| `2957da3`, `46194cc`, `4b5f5a6` | Earlier hardlink resize refusal before draining unrelated pending data; staged allocation/link proofs | 22 guest cases PASS, prior allocation/link regressions PASS. |
| `614b7b3`, `d4058a7` (same immutable guard as compact branch `32d0090`) | Compact checked immutable file cache, exact inline capacity and small run arrays | 6000 files: 31,504,384 → 1,724,160 active kmalloc bytes in initial measured comparison; all regular read and ordinary RW regression suites passed. |
| `917e3ec`, `e8c2ea8` | ASCII word hash/equality shortcuts, exact volume UpCase and UTF-8 fallback | 432 samples; warm stat 1.029–1.061× per boot, cold stat 1.037–1.078×, mixed warm 1.023–1.028×. 38 actual boundary/casefold file pairs. |
| `902abbe` | Common folded prefix of complete validated sorted immutable I30 snapshot | 864 normal and 162 warm-block/reclaimed-dentry samples, zero actual disk sectors in latter; common CPU stat ~1.05× and long prefix ~1.10×, diverse control parity. |
| `b75f205` | 32KiB random / bounded128KiB sustained forward MFT prefetch | 864 samples; cold sequential metadata/small files 1.06–1.17× across boots, +192 sectors (~96KiB) each sequential workload; random sector counts identical. |
| `6b90bd6`, `a2f7fb1` | One verified readonly $UpCase mapping, actual bounded batched buffer reads with explicit wait/error checks | 288 samples; mount 11.847→9.832ms (1.20–1.24× every boot), same sectors, stock18.540ms; 6 actual required-read EIO failures properly refuse mount. |
| `c730ad5` | Reuse the already validated DATA attr instead of duplicate record walk | 864 normal and 162 zero-IO control samples. Common/varied CPU stat ~1–3% better, common cold sequential stat 1.027–1.069× each boot; other workloads mainly parity/mixed. No checks skipped. |

Negative CRC32C experiment remained separate (`rust-ntfs-kernel-crcperf`,
`d82f4c6` / `bbd3a73`), 504 matched samples including hardware-exposed guest
CPUID: no robust gain. Not merged into this checkout.

## Final direct comparison with actual stock kernel ntfs3

Arch Linux 7.3.8-arch1-1, Rust 1.100.1, x86-64 QEMU TCG guest, 2 vCPU/768MiB.
Three matched boots, three repetitions and two drivers per boot, ten workload
cache combinations = **180 samples**. Actual native-created synthetic complex
and sparse images, same content/checksums and unchanged whole-image hashes.
Medians below are directly from the final source, not multiplied speedups
across intermediate branches.

| Workload | Cold ms, ours / ntfs3 | Cold native/ours | Warm ms, ours / ntfs3 | Warm native/ours |
|---|---:|---:|---:|---:|
| Sequential 64MiB | 49.009 / 85.778 | 1.750× | 18.896 / 21.092 | 1.116× |
| 2048 random 4KiB | 334.830 / 329.979 | 0.986× | 4.540 / 4.419 | 0.973× |
| List 180 entries ×10 | 4.332 / 14.687 | 3.390× | 0.619 / 2.896 | 4.679× |
| Stat 180 files | 7.530 / 8.321 | 1.105× | 0.908 / 0.788 | 0.868× |
| Small read 180 files | 12.725 / 17.895 | 1.406× | 1.812 / 1.673 | 0.923× |

Final 6000-file guest allocator profile: active kmalloc bytes grew by
**1,772,288** (~1.69MiB) for this driver versus initial 31,504,384 (~30.04MiB,
94.4% reduction), stock **6,168,576** (~5.88MiB) in final guest. This is active
kmalloc object allocation only, not RSS/whole filesystem memory, and excludes
separate inode/page cache allocations.

## Final concurrent ordinary data reads

Three matched boots, four repetitions, two drivers, 1/2/4 readers,
sequential64MiB and 4096 random4KiB reads (16MiB), each cold and warm: **288
samples**, same aggregate work for all thread counts. Checked every read's
length and expected boundary bytes/checksum, independent final standard full
file hashes, immutable volume SHA, real guest disk sector counters.

| Workload / threads | Cold ours / ntfs3 ms | Warm ours / ntfs3 ms |
|---|---:|---:|
| Sequential / 1 | 41.510 / 82.921 | 18.466 / 20.996 |
| Sequential / 2 | 39.307 / 83.190 | 17.726 / 19.243 |
| Sequential / 4 | 44.148 / 88.941 | 18.957 / 20.050 |
| Random / 1 | 707.757 / 713.636 | 10.167 / 9.898 |
| Random / 2 | 454.577 / 456.055 | 10.051 / 9.950 |
| Random / 4 | 324.269 / 327.599 | 10.285 / 10.312 |

Cold sequential is 2.00× / 2.12× / 2.02× faster with 1/2/4 readers; random
parity, both benefit from concurrent outstanding IO. The median cold sequential
sector count is identical (131072); random sectors are also identical per
thread-count median, warm sectors zero. Two guest vCPUs limit scaling and
these are not real-hardware production benchmarks.

## Tests and limits

Final parser suite **108 passed, 2 ignored external-fixture tests, 0 failed**;
ordinary read-only smoke including malformed volume refusal, Unicode lookup,
large/fragmented/sparse reads, mmap, independent SHA, concurrent readstress
and actual I/O fault/error tests, attribute-list, compression, DOS alias
suites passed. Intermediate compact and mount stages also exercised geometry,
MFT list, streams, statfs, ordinary overwrite and resident-link smoke, as
recorded in their own evidence. See `evidence/read-final/` and each stage doc
for exact samples and regressions. All QEMU runs used newly created or copied
private regular image files; the host never loaded this module and no real
physical device, system mount, boot configuration or main branch was touched.

This remains an experimental prototype, not a fully compatible or production
safe NTFS implementation. The custom journal is not native Windows `$LogFile`,
write features are bounded and incomplete, and any production write claim
requires separate much broader verification. Do not mount real Data or load
this experimental module on the host. Cold sequential/list wins do not mean
all operations are faster: random reads generally near parity, stock remains
faster in warm metadata and some other workloads. Results apply only to
these matched guest fixtures and measured cache regimes.

Additional nested mixed-workload/EOF read evidence: [READMIXED.md](READMIXED.md).
