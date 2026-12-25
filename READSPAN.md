# Sparse-boundary fragmented direct-read folios (read-only)

A large folio whose initialized physical span crosses a small number of unaligned
run boundaries can issue multiple bounded BIOs. Adaptive order 4 is enabled
only if no more than one eighth of complete large folios intersect such
boundaries. Dense fragmentation stays at order 0. Preflight every span and
allocate all BIO descriptors without reclaim before issuing any; up to 16
sub-BIOs, direct aligned initialized ranges only. The atomic pending sentinel
prevents an early completion from unlocking the folio before all submissions;
one failure makes the whole folio fail, and the final completion unlocks it
exactly once under RCU. On an unsupported span (hole/compression/EOF/unaligned)
or allocation failure, fall back to ordinary checked reads. Keep read-only
semantics; no mapping mutation or new write capability. An enabled dynamic
debug marker confirms the actual multi-BIO path; default logs remain quiet.

## Matched performance

Three independent QEMU TCG boots, 2 vCPU/768MiB, pinned host 0,1. In each guest
rotate the exact compiled prior commit 452927a, this implementation, and
native Linux 7.3.8 ntfs3 six times on identical regular disposable 128MiB
NTFS images with the same 4200-cluster (17.2 MB) file: 81 runs (80 reversed
4K physical islands followed by a contiguous tail), 4096 runs (4095 reversed
4K islands and a contiguous tail). Cold drops guest page cache; warm repeats. Identical
checksums and read-only image SHA enforced; 648 timed samples, 18 per cell.
Median across all samples, not best run:

| Data / operation | Exact old (ms) | New (ms) | Stock ntfs3 (ms) | Stock/new |
|---|---:|---:|---:|---:|
| 4096-runs mmap-page-touch cold | 31.166 | 30.740 | 43.285 | 1.41× |
| 4096-runs mmap-page-touch warm | 6.060 | 6.029 | 6.069 | 1.01× |
| 4096-runs random4K cold | 125.167 | 124.474 | 917.440 | 7.37× |
| 4096-runs random4K warm | 4.704 | 4.596 | 4.856 | 1.06× |
| 4096-runs seq128K cold | 29.867 | 29.369 | 34.322 | 1.17× |
| 4096-runs seq128K warm | 5.511 | 5.489 | 5.671 | 1.03× |
| 81-runs mmap-page-touch cold | 25.492 | 21.025 | 30.474 | 1.45× |
| 81-runs mmap-page-touch warm | 6.216 | 4.913 | 6.269 | 1.28× |
| 81-runs random4K cold | 318.615 | 296.546 | 289.044 | 0.97× |
| 81-runs random4K warm | 4.721 | 4.618 | 4.660 | 1.01× |
| 81-runs seq128K cold | 24.201 | 13.428 | 24.840 | 1.85× |
| 81-runs seq128K warm | 5.550 | 4.632 | 5.630 | 1.22× |

The 81-run cold sequential path is 1.80× faster than the exact old module,
1.85× faster than native. Cold mmap benefits; cold random remains ~3% slower
than native. 4096-run random retains the prior ~7.4× cold benefit but the
new path is not a new improvement for dense fragmentation. Cold random
timings were bimodal by guest boot; the old/new same-guest comparison
eliminates the misleading separate-VM discrepancy. See all 648 samples in
results/readspan-compare-raw.txt. This measures the specified synthetic cases,
not general storage performance.

## Verification

- 66 nonignored host unit tests (one explicitly skipped native DOS fixture),
  baseline actual RO suite, readstress including fault/mmap/unload, malformed
  and large-run tests. 
- Dynamic debug confirms a real 16-span 64KiB folio for an 82-run image in
  the middle of a mapped file. Persistent and one-shot faults at VCN 1027:
  read error behavior, demanded failure, mmap SIGBUS, successful retry,
  unaffected data, clean module unload. Entire RO image unchanged.
- Stock and both experimental module identities are checked before the
  rotated benchmark; never load experimental modules into the host.
