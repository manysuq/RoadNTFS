# Bounded artifact reuse: matched ordinary scorecard

Two paired repeats for each fixture/arm, same 64 × 16-KiB high-entropy revisit sequence as #66 and equal guest configuration. The separately generated module uses bounded scratch recycling and deterministic predecessor/checkpoint reconstruction reuse. The original mount path, live census/guard/HOME comparison, DATA witness reads, exact future proof, descriptor wire and fences have not been relaxed. Shadow is functional only. See [implementation/reproduction](README.md) and [earlier partial timing profile](PRELIMINARY.md).

Times below are medians in ms; only two observations per condition, not a significance claim. Warm includes close/unmount. CPU refers to the guest application process including system calls, not aggregate guest/host CPU. Pwrite/fsync sums are syscall elapsed times; mount/open and drain are elapsed boundaries.

| Fixture | Writer | Warm wall | Warm CPU | Mount/open | pwrite Σ | fsync Σ | Drain | Flush | KiB written |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sparse | #63 adaptive S | 320.57 | 169.20 | 257.80 | 10.11 | 283.33 | 26.31 | 137 | 1600 |
| sparse | #66 Witness-S | 291.49 | 163.72 | 267.75 | 10.23 | 256.10 | 24.36 | 73 | 1600 |
| sparse | reused artifacts + scratch | 288.36 | 141.79 | 271.48 | 10.67 | 250.25 | 26.31 | 73 | 1600 |
| sparse | native ntfs3 | 137.67 | 39.91 | 40.81 | 10.31 | 117.28 | 8.95 | 65 | 1532 |
| dense | #63 adaptive S | 358.81 | 220.57 | 329.90 | 10.16 | 321.64 | 25.77 | 137 | 1600 |
| dense | #66 Witness-S | 406.12 | 251.63 | 363.28 | 13.41 | 363.43 | 27.69 | 73 | 1600 |
| dense | reused artifacts + scratch | 359.49 | 212.83 | 361.00 | 11.59 | 319.47 | 27.45 | 73 | 1600 |
| dense | native ntfs3 | 144.37 | 40.89 | 42.40 | 10.49 | 124.19 | 9.06 | 65 | 1536 |

## Same-trial differences and uncertainty

Positive % means lower cost than the corresponding unmodified #66 one-fence Witness (wall or CPU). Ratios compare fast and ntfs3 warm median time.

**Sparse**:

- Pair 1: wall 304.13 → 254.21 ms (+16.4%); CPU 172.59 → 131.14 ms (+24.0%).
- Pair 2: wall 278.85 → 322.51 ms (-15.7%); CPU 154.85 → 152.45 ms (+1.5%).
- Fast median still takes 2.09× the native ntfs3 time.

**Dense**:

- Pair 1: wall 387.05 → 365.58 ms (+5.5%); CPU 247.11 → 210.43 ms (+14.8%).
- Pair 2: wall 425.20 → 353.39 ms (+16.9%); CPU 256.15 → 215.22 ms (+16.0%).
- Fast median still takes 2.49× the native ntfs3 time.

The two mechanisms were measured jointly, so these rows do not attribute any observed saving to one alone. They delete repeated deterministic reconstruction and allocation cycles, not required live validation. Full same-trial values above must be considered when judging a noisy short software-emulated workload. Additional flush reduction did not occur: every fast application run still had 73 flushes, wrote 1600 KiB, and read 256 KiB of warm disk data. The four stock observations included one lower metadata-write count in this new two-repeat matrix; actual stock byte counts are retained per run, not forced to the earlier #66 count. The older preliminary profile found the live MFT census cost grew markedly with fixture size; this patch correctly leaves that cost in place.

## Clean functional checks

- **16/16** paired application runs and **2/2** separate shadow runs. All 14 Road-family images matched the independent byte oracle and all 18 images passed complete target/reserve and native bitmap/read-only ntfs3 checks. All 10 Witness-family images passed unchanged clean Witness reopen.
- Every fast or shadow run recorded exactly 62 prior-artifact hits, 62 checkpoint-artifact hits and 61 zeroed scratch reuses. Each of the 124 prior and 124 checkpoint shadow hits across the two fixtures recomputed the exact bytes with the original builders and compared them.
- Same stock kernel 7.3.8-arch1-1, Rust 1.100.1 Arch build, GCC 14.2, pahole 1.30, QEMU 10.0.13 TCG, two vCPUs and 512 MiB. All guest atomic minimum/maximum reports remained 0/0. See [machine-readable timings and module/image hashes](fast-results.json).

## Next priority

The goal remains ntfs3-like elapsed time under an explicit stronger contract. The preliminary profile argues against treating total flushes as the entire bottleneck. A useful next controlled experiment groups independent old destination reads and independently submitted D replica writes to reduce serial completion latency, without deleting a required fence or changing the feature contract. On dense metadata, investigate retaining bounded coherent bystander block references and comparing the exact current bytes in larger groups (never omit any live byte or let a stale cache prove ownership). A production incremental ownership index would require a new explicit exclusivity/change-tracking proof; the current full audit cannot simply be turned off and called equivalent.

No recovery, interruption experiment, physical media, or actual atomic primitive was exercised. The experiment is not a storage qualification; keep the normal strict path unchanged.
