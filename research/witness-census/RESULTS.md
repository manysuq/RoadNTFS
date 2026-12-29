# Exact grouped live MFT comparison: clean paired scorecard

3 paired repetitions per fixture, 64 serial 16-KiB high-entropy overwrites with fsync each. Both Road arms use one identical instrumented module and #68 grouped DATA/D completion, differing only in the live MFT comparison transport. Native ntfs3 is the distro module. QEMU TCG, Arch Linux 7.3.8, virtio-blk raw cache=none.

Times are medians, milliseconds. Warm includes close/unmount; CPU is the application process including system calls, not aggregate QEMU or guest CPU. All disk counts are actual guest diskstats deltas.

| Fixture | Writer | Warm wall | Warm CPU | Mount/open | pwrite Σ | fsync Σ | Drain | Warm read KiB | Cold write KiB | Cold flush |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| sparse | #68 scalar stream control | 247.79 | 139.91 | 268.95 | 10.57 | 209.36 | 27.40 | 256 | 1600 | 73 |
| sparse | fresh folio-batch stream | 247.73 | 135.70 | 275.38 | 10.34 | 210.64 | 26.03 | 256 | 1600 | 73 |
| sparse | native ntfs3 | 163.28 | 47.73 | 46.76 | 13.08 | 140.41 | 8.37 | 0 | 1536 | 65 |
| dense | #68 scalar stream control | 321.83 | 199.68 | 394.68 | 10.46 | 279.96 | 27.63 | 256 | 1600 | 73 |
| dense | fresh folio-batch stream | 307.80 | 188.40 | 375.51 | 10.58 | 266.90 | 29.61 | 256 | 1600 | 73 |
| dense | native ntfs3 | 165.92 | 45.26 | 46.91 | 12.79 | 145.75 | 8.77 | 0 | 1536 | 65 |

## Exact census work and timing

The census elapsed counter covers the full live input comparison, bitmap/key checks and retained audit logic, not only the C memory comparison. Equal input byte and native-group counts are required pairwise. The candidate must compare every native live block via an eligible fresh coherent reference or the original reader.

| Fixture | Census path | Elapsed ms | Canonical compared bytes | Native blocks | Hit/full audit | Fresh spans | Folio batches | Hot/fallback pages |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| sparse | wave | 9.07 | 5571200 | 1088 | 64/0 | 0 | 0 | 0/0 |
| sparse | census | 8.98 | 5571200 | 1088 | 64/0 | 128 | 128 | 1088/0 |
| dense | wave | 66.46 | 72688256 | 17472 | 64/0 | 0 | 0 | 0/0 |
| dense | census | 56.13 | 72688256 | 17472 | 64/0 | 384 | 896 | 17472/0 |

Positive percentages mean lower elapsed cost in the candidate versus its same-trial #68 control.

**Sparse**:
- Pair 1: census 9.07 → 8.81 ms (+2.9%); wall 244.88 → 247.73 (-1.2%); CPU 139.91 → 135.70 ms.
- Pair 2: census 9.01 → 8.98 ms (+0.3%); wall 247.79 → 242.52 (+2.1%); CPU 139.50 → 134.31 ms.
- Pair 3: census 9.20 → 11.25 ms (-22.3%); wall 257.31 → 270.99 (-5.3%); CPU 140.89 → 148.92 ms.
- Candidate median wall takes 1.52× the stock ntfs3 time.

**Dense**:
- Pair 1: census 66.15 → 57.14 ms (+13.6%); wall 311.45 → 301.85 (+3.1%); CPU 197.22 → 185.70 ms.
- Pair 2: census 66.46 → 56.13 ms (+15.5%); wall 321.85 → 307.80 (+4.4%); CPU 199.68 → 191.26 ms.
- Pair 3: census 66.92 → 55.96 ms (+16.4%); wall 321.83 → 345.52 (-7.4%); CPU 200.71 → 188.40 ms.
- Candidate median wall takes 1.86× the stock ntfs3 time.

## Interpretation and next architectural gate

The dense reduction in census elapsed is consistent across the three pairs, but end-to-end wall movement is modest and mixed. Sparse shows no compelling improvement. The candidate is an opt-in research path, not a basis for a production default. In these warm runs every candidate page was eligible for the new hot path; the fallback remains the original reader, and this positive matrix did not exercise a cache miss, a malformed folio, or an I/O failure. No such condition was deliberately created.
- sparse: full census median 9.07 → 8.98 ms (1.0% less), warm CPU 3.0% less, warm wall 0.0% less.
- dense: full census median 66.46 → 56.13 ms (15.5% less), warm CPU 5.6% less, warm wall 4.4% less.

This grouped path reduces actual independent cache lookups; it does not reduce bytes compared. The dense 64-sync workload compares about 69.3 times its 1 MiB application payload in canonical census bytes. Source review also confirmed that the matching kernel lib/string.c memcmp already compares machine words when the architecture supports efficient unaligned access. A small comparator loop change is not an asymptotic fix.

With the current exact live-equality contract, if any live byte may independently change and we have no trusted proof of which bytes changed, an exact comparator must inspect every such byte: two states differing solely at one uninspected byte are indistinguishable to it. Grouping and faster coherent reads can improve the constant, not the linear input-size cost. This is separate from transaction crash recovery.

A genuinely different scaling strategy would require an explicit mutation-authority/change-tracking contract, independently proven to cover every relevant writer and invalidated on loss of authority. Under that separate contract one could investigate a complete initial census plus inductively verified bounded metadata edits and fail-closed revalidation on uncertainty. It would not be equivalent to detecting arbitrary live native alterations unless the new authority really covered those alterations. Do not silently substitute that for the present full check, and do not infer the requisite authority from a dirty bit, a warm folio, an ordinary successful mount, or unsupported atomic capability. The original complete live path remains the safe reference.

## Functional checks

- 18/18 paired application runs and 2/2 separate full shadow controls completed. 14/14 exact whole Road-image byte oracles, 20/20 independent native readonly boots with unchanged bytes, and 14/14 unchanged clean Witness reopens.
- Each shadow compared every grouped span again by the original exact scalar coherent path, with #67 native artifact and #68 old DATA/D shadow checks intact. Candidate compares the same live bytes and native groups as the control on all completed runs. The ordinary positive tests do not establish non-happy-path lifetime or error behavior.
- All Road writes retained 1600 KiB / 73 cold flushes and the unchanged wire/fence contract. Virtio atomic min/max remains 0/0; no actual atomic primitive or interrupted-recovery claim.
