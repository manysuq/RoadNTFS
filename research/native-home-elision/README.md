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
