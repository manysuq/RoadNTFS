# Matched ordinary completion-wave results

3 paired repetitions per fixture, 64 serial 16-KiB high-entropy overwrites with fsync after each, whole close/unmount included in warm time. Both fast and wave use the identical instrumented module and #67 artifact reuse; stock and #66 use their original modules. QEMU TCG, Arch Linux 7.3.8, virtio-blk raw cache=none.

CPU is the guest application process including system calls, not aggregate guest/host time. Times are medians, ms. Diskstats are actual guest counters. No claim for different hardware or for interrupted persistence.

| Fixture | Writer | Warm wall | Warm CPU | Mount/open | pwrite Σ | fsync Σ | Drain | Warm read KiB | Cold write KiB | Cold flush |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sparse | #66 Witness-S | 300.53 | 171.68 | 258.66 | 10.02 | 264.46 | 25.48 | 256 | 1600 | 73 |
| sparse | #67 sequential control | 249.87 | 132.69 | 264.06 | 9.45 | 215.38 | 24.34 | 256 | 1600 | 73 |
| sparse | grouped read + D | 240.14 | 138.43 | 271.66 | 10.20 | 202.56 | 26.66 | 256 | 1600 | 73 |
| sparse | native ntfs3 | 154.25 | 42.98 | 43.92 | 13.03 | 131.80 | 8.64 | 0 | 1536 | 65 |
| dense | #66 Witness-S | 348.76 | 221.68 | 348.61 | 10.28 | 312.95 | 26.43 | 256 | 1600 | 73 |
| dense | #67 sequential control | 342.35 | 203.01 | 327.33 | 10.57 | 304.24 | 24.57 | 256 | 1600 | 73 |
| dense | grouped read + D | 290.03 | 185.30 | 359.75 | 9.61 | 253.64 | 26.12 | 256 | 1600 | 73 |
| dense | native ntfs3 | 127.85 | 40.17 | 41.69 | 10.01 | 108.83 | 8.35 | 0 | 1536 | 65 |

## Same-module sections (elapsed, ms)

Old reads include obtaining/coherent completion/copy; D time excludes decision encoding and the following fence. The vote, D and all-fence rows are separately measured. No overlap between the old read and D completion phases. Sequential D waits for two replica writes separately; grouped D waits both after submission.

| Fixture | Transport | Old read | Vote | D writes before fence | All fences | Read groups | D decisions |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| sparse | fast | 21.40 | 0.15 | 28.26 | 52.55 | 256 | 64 |
| sparse | wave | 8.32 | 0.07 | 20.22 | 57.51 | 64 | 64 |
| dense | fast | 22.44 | 0.08 | 33.75 | 57.15 | 256 | 64 |
| dense | wave | 8.36 | 0.07 | 22.13 | 54.00 | 64 | 64 |

Positive percentages below mean lower cost in the wave versus the same-trial sequential control.

**Sparse**:
- Pair 1: read+D 49.65 → 31.74 ms; wall 249.87 → 272.42 (-9.0%); CPU 132.69 → 155.07 ms (-16.9%).
- Pair 2: read+D 59.10 → 28.54 ms; wall 269.24 → 240.14 (+10.8%); CPU 135.26 → 138.43 ms (-2.3%).
- Pair 3: read+D 47.09 → 26.59 ms; wall 237.24 → 237.59 (-0.1%); CPU 125.92 → 130.27 ms (-3.5%).
- Wave median wall is 1.56× the stock ntfs3 median.

**Dense**:
- Pair 1: read+D 56.63 → 31.94 ms; wall 343.46 → 344.67 (-0.4%); CPU 214.61 → 218.91 ms (-2.0%).
- Pair 2: read+D 52.44 → 30.86 ms; wall 315.62 → 283.89 (+10.1%); CPU 191.25 → 177.17 ms (+7.4%).
- Pair 3: read+D 56.19 → 28.23 ms; wall 342.35 → 290.03 (+15.3%); CPU 203.01 → 185.30 ms (+8.7%).
- Wave median wall is 2.27× the stock ntfs3 median.

## Interpretation

The grouped design is a real completion-path improvement in this ordinary synthetic workload, not just a changed count. Both read and pre-fence D costs fell in every matched pair. The end-to-end benefit is much smaller, especially on the sparse fixture. The dense fixture still pays a large exact admission/census cost; the earlier #67 profile measured its full live census at about 62 ms. No claim that a faster group makes the entire driver stock-fast.
- sparse: median read+D 49.65 → 28.54 ms (42.5% less); warm wall median 3.9% less.
- dense: median read+D 56.19 → 30.86 ms (45.1% less); warm wall median 15.3% less.

Next investigation: the exact live MFT comparison cost rises with metadata size. Reuse of bounded coherent buffer references or a grouped exact byte comparison could reduce repeated cache lookup and mapping work, but must show that references are still current, check invalidation/error state, compare every live byte and retain the independent audit. A new incremental ownership proof would require a separately defined exclusivity/change-tracking contract; do not silently omit the existing full census.

## Functional checks

- 24/24 paired application runs and 2/2 separate shadow runs. 20/20 Road full-image byte oracles, 26/26 independent native readonly boots with unchanged bytes, and 20/20 unchanged clean Witness reopens.
- Each instrumented sequential/wave application run has 256 exact old reads, 64 decisions, and the same 73 cold flushes; the transport comparison changes groups, not the application work or durability boundary. Both grouped shadow runs additionally compare every old read with the ordinary coherent reader and reread both complete replicas after the same fence. The #67 artifact shadow checks remain intact.
- Every Witness atomic capability report remains 0/0. This is purely ordinary-path evidence, not an actual untorn write or recovery qualification. No production admission/default change, physical media, interruption, or fault injection.

Per-trial sanitized evidence is retained in the resume JSON group files. Source lives on the persistent development host; all builds and tests used an expendable cloud workspace.
