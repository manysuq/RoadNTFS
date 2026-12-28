# Experimental full-page replacement in pipelined native HOME retirement

**Ordinary-path pilot, default disabled.** Only ordinary disposable QEMU
images may use this laboratory module. No host installation or real volumes.

Every acknowledged DATA page in the preceding selection remains represented
by its immutable old journal bank until the next publication. The succeeding
bank always writes its complete descriptor, all DATA postimages and native
SI postimages. An old DATA HOME write is redundant only when a fully validated
new postimage covers precisely the same physical address, owner number,
sequence and logical page. The old bank remains intact during staging; the
unchanged pair of persistence boundaries still separates the proposed bank
and surviving HOME writes from publication, and separates publication from
the acknowledgement. Native SI HOME and final clean drain are unchanged.
No cold activation/recovery path is enabled or claimed.

For N nonoverlapping updated data blocks the full DATA WAL architecture needs
N journal + N eventual native writes, plus headers, selection and metadata.
Even if every new epoch overwrites the same pages, each still needs the two
publication persistence edges. This candidate affects actual native HOME
bytes for exact replacement, not durability or required mutation visibility.

## Ordinary two-owner gate

The actual isolated module passed the existing cross-owner native SI test,
with two common-MFT-page targets and two separate-MFT-page targets, two
ordinary write mounts for each layout. Each mount performs three two-owner
cohorts with alternating 2-of-4 page overlap and the original visible readback
checks. Each omitted exactly 8 prior DATA HOME pages, then drained cleanly.
24 individual fsync acknowledgements, full independent raw volume and actual
SI checks, and four stock ntfs3 read-only remounts passed.
[Raw positive result](ordinary.json).

    make v4-elide-module KDIR=/path/to/rust-enabled/kernel/build RUSTC=/path/to/matched/rustc PAHOLE=/path/to/pahole
    # RK_SWAP_* environment as in prior QEMU tests:
    b=build/roadntfs-v4-elide/rust_ntfs.ko
    python3 research/cohort-native-times/check_v4.py --module "$b" --elide
    python3 research/native-home-elision/bench.py --module "$b"

This is not qualification of interrupted writes, and the feature is not the
default. Timed matched workload matrix is separate.


## Matched matrix (2026-12-28)

One binary, both modes use the same pipelined complete WAL and native SI.
Default full retirement versus exact replacement versus stock ntfs3.
A fresh copy of the same prepared image per run; each profile rotates
three trial orders. Ordinary writes, fsync(s), close and full clean drain
included; mount, fixture preparation and independent byte checks excluded.
The four small profiles issue 64 separately acknowledged writes; the stream
writes 128×128 KiB to the preallocated 16-MiB file and fsyncs once. All
45 runs (3456 pwrites and 2313 fsyncs) checked the whole 16-MiB target,
the untouched 16-MiB bystander, allocation bitmap and actual native
mtime/ctime after close. Partial overlap uses unaligned 12,505-byte writes.

| Workload | Base, ms | Elision, ms | ntfs3, ms | Elision/base paired ratios | Base/elision/ntfs3 KiB written (medians) | Flush counts base/elision/ntfs3 |
|---|---:|---:|---:|---|---|---|
| disjoint | 239.26 | 209.05 | 127.63 | 1.547, 0.874, 0.834 | 3076 / 3076 / 1528 | 130 / 130 / 65 |
| half-overlap | 182.43 | 222.08 | 130.24 | 1.385, 1.217, 1.112 | 3076 / 2572 / 1536 | 130 / 130 / 65 |
| repeat | 187.38 | 193.33 | 98.48 | 1.187, 0.905, 0.847 | 3076 / 2068 / 1504 | 130 / 130 / 65 |
| stream | 928.46 | 884.05 | 216.87 | 0.904, 1.064, 1.024 | 32868 / 32868 / 16392 | 6 / 6 / 2 |
| partial-overlap | 180.15 | 172.45 | 84.23 | 1.169, 0.914, 0.957 | 3076 / 2572 / 1472 | 130 / 130 / 65 |

This is a write-traffic reduction, **not a demonstrated speedup**. Full-page
half-overlap reduced write traffic 16.4% but all three paired elapsed
measurements regressed. Repeated same-page transactions reduced traffic
32.8% but the elapsed results were mixed. Partial overlap was mixed as
well. No savings in a disjoint stream: both variants emit 32,868 KiB for
16 MiB of application data (stock 16,392 KiB). The stream remains roughly
four times the stock elapsed time. The unchanged publication waits and CPU
costs remain substantial; these TCG numbers are not physical flash wear or
latency predictions.

### Exact accounting and design implications

For the isolated 64×16 KiB aligned run the original v4 wrote 769 complete
4-KiB blocks: 256 DATA journal + 256 DATA HOME + 64 header + 64 ACTIVE +
64 native SI journal + 64 native SI HOME + one final CLEAN. In the repeated
case 252 intermediate HOME blocks can be omitted and the final four cannot.
Two persistence edges per decision plus final CLEAN explain 130 observed
flushes; removing DATA transfers did not remove the need for either edge.
For stream: 4096 DATA journal + 4096 DATA HOME + 18 header + 2 ACTIVE +
2 SI journal + 2 SI HOME + 1 CLEAN = 8217 blocks. The two 8-MiB transactions
plus final drain yield six flushes.

Stock ntfs3 is the baseline for ordinary native semantics, not an
equivalent complete user-DATA redo protocol. A universal 1× write-amplification
claim for fresh full-DATA WAL plus unchanged native extents would require
both new images in two places, and cannot be obtained by scheduling alone.
Architectural options for subsequent distinct experiments include direct
placement of new data in reserved extents followed by correctly integrated
native ownership/metadata transitions, or a separately qualified compact WAL
format. Neither follows from this work. FUA batching may reduce submission
overhead on supporting devices, but cannot eliminate the before/after
persistence relationships. Do not select elision by default from these
mixed/negative elapsed measurements.

[Machine-readable matched matrix](matched.json), including every operation's
latency, true native clocks, actual I/O counts and omitted-page count.
