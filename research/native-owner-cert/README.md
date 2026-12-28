# Experimental fixed-layout admission certificate

Opt-in, private research derivative of #47's pinned six-inode v4 external kernel module. **Not for real volumes or host module loading.** The problem addressed is repeated ownership verification for distinct newly written inodes, not WAL bandwidth for an already active streaming inode.

The previously tested default scans every initialized native MFT record separately for each newly verified inode. In the fixed-layout experimental v4 mount no create, unlink, truncate, allocation or runlist mutation is supported. A successful single check that *all* allocated nonresident physical intervals on that mounted volume are disjoint is therefore sufficient for later admissions. Sort **half-open physical intervals**, from every active record and stream including extensions, named streams and metadata; reject attribute lists. Do not retain the intervals and never write a certificate to disk. A successful proof is scoped to one exclusively mounted volume under write_lock. If layout-changing operations are ever allowed, this path must be disabled until those operations maintain or invalidate that evidence.

The fresh target FILE identity/sequence, unique unnamed DATA, native flags, current size/initialized size/runlist, MFT overlap and allocation bits are checked as in the original path for each new owner. Writes still use the same v4 full DATA WAL and native SI. Unsupported layouts, global overlap, a too-small work budget or allocation failure do **not** override scalar admission: the module runs its original full per-target check instead. Global success is sufficient but not necessary for a particular file. Other modes never consult the proof, and a fresh mount recomputes it.

Scratch: up to 8192 pairs of u64 (128 KiB), allocated lazily and freed immediately. Sorting costs O(E log E) for E physical extents; previously a fresh census of N records cost at least O(N) for each of W newly written files. A complete target bitmap walk still scales with its allocation. A single tiny or fragmented workload can lose; enable nothing by default.

## Reproduce ordinary tests

    make v4-cert-module KDIR=/path/to/rust-enabled/kernel/build RUSTC=/path/to/matched/rustc PAHOLE=/path/to/pahole
    # QEMU test environment: RK_SWAP_MODULES etc., as in ../native-f-source/
    b=build/roadntfs-v4-cert/rust_ntfs.ko
    python3 research/mount-owner-clocks/positive.py --module "$b" --cert
    python3 research/mount-owner-clocks/positive.py --module "$b" --cert-fallback
    python3 research/native-census-window/paired.py --cert-module "$b"
    ROAD_NORMAL_BYSTANDERS=1024 python3 research/native-census-window/paired.py --cert-module "$b"

Each test creates only regular image files in its own temporary directory. Recovery under interrupted writes is not tested here. These results do not qualify production use, general mutable NTFS, or Windows interoperability. No change to the original build or to the original default admission behavior.
