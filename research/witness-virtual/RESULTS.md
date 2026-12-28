# Matched clean results: Witness-S on plain virtio-blk

**The shared fence worked on the ordinary path. It did not deliver stock speed or establish recovery.** The guest reported an atomic-write unit minimum and maximum of **0 / 0 bytes**. This configuration is ineligible for a durability-qualified Witness mode. No physical target, interrupted operation, ordinary module change, or weaker fallback was used.

All rows: three runs per fixture/arm, 64 serial 16-KiB high-entropy overwrites with an fsync each. Times are medians, in milliseconds. “Warm” includes close/unmount; “cold” includes mount/open too. Cold writes and flushes are actual guest diskstats deltas and were invariant across all repetitions.

| Fixture | Writer | Warm ms | Cold ms | Warm reads KiB | Cold writes KiB | Cold flushes |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| sparse | #63 adaptive S | 306.51 | 571.86 | 0 | 1600 | 137 |
| sparse | Witness, one fence | 306.01 | 569.10 | 256 | 1600 | 73 |
| sparse | Witness, two fences | 387.26 | 691.25 | 256 | 1600 | 137 |
| sparse | native ntfs3 | 148.56 | 191.66 | 0 | 1536 | 65 |
| dense | #63 adaptive S | 353.20 | 694.32 | 0 | 1600 | 137 |
| dense | Witness, one fence | 339.37 | 678.14 | 256 | 1600 | 73 |
| dense | Witness, two fences | 367.29 | 703.40 | 256 | 1600 | 137 |
| dense | native ntfs3 | 154.37 | 195.66 | 0 | 1536 | 65 |

## What changed

Compared with the otherwise identical two-fence Witness control, one fence removed exactly one flush per application sync: **137 → 73** over 64 calls. The remaining eight-flush gap to stock (73 vs 65) is outside the repeated DATA/D fence that was removed. Adding witnesses did not add written bytes on these images: votes fit in the already replicated 4-KiB decision pages. It did add 256 KiB of warm device reads and eight more KiB at mount vs the #63 control. No assumption that cached reads are cheap on a different medium.

- **Sparse**: Witness took 2.06× the stock time on median, 0.998× the #63 time. Compared to the matched split control the three same-trial savings were +147.0, +22.8, +92.4 ms (positive is faster).
- **Dense**: Witness took 2.20× the stock time on median, 0.961× the #63 time. Compared to the matched split control the three same-trial savings were +34.8, -0.6, +31.2 ms (positive is faster).

These are short TCG runs on one cloud machine, not a general throughput claim. The fence-count change is repeatable; the latency difference against #63 is much smaller than the gap to stock. The first useful profile is now elapsed time for destination reads, the ownership/admission proof and metadata checkpoint work side by side, rather than assuming a flush count predicts ns.

## What passed

- **24/24** matched application runs. All 18 Road-family final 128-MiB images matched an independent host byte model. The six stock images were checked natively, not claimed byte-identical to the Road layout.
- **24/24** separate read-only native ntfs3 boots checked the complete target and reserve streams and did not change disk bytes. The external NTFS tools also checked both streams and the bitmap.
- **12/12** Witness-family clean reopens verified the final decision votes after three-bank wrap and left every byte unchanged. The zero/EQ and upper-bound bit-index certificate unit cases passed independently.
- Guest/image geometry: 512-B logical / 4096-B physical, single virtio raw image, cache=none. Arch kernel and stock ntfs3 7.3.8-arch1-1, Rust 1.100.1 (Arch), GCC 14.2 for the Road C shim, pahole 1.30, QEMU 10.0.13 TCG, 2 vCPUs / 512 MiB. Module digests, seed digests, run order, reads and per-run timing summaries: [clean-results.json](clean-results.json).

No OPEN recovery, interruption experiment, or untorn-write primitive was exercised. A clean hash match is not a bound on crash failure probability. Production admission stays separate from this model. See [the experiment and reproduction commands](README.md).
