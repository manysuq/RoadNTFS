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


## Ordinary matched results (2026-12-28)

Actual module, same six preallocated 512-KiB files, same initialized image bytes for all three variants at each density. Per VM: six fresh inodes, 12 sequential 16-KiB overwrites with a separate fsync each, close, unmount. Full file contents, bitmap and raw native clocks verified outside timing. Three rotated orders of scalar/certificate/stock-ntfs3. QEMU TCG, 2 vCPU and 512 MiB; small sample, not a physical-device claim.

| MFT records | Variant | Admission of six owners, ms | Workload incl. final drain, ms | Mount + workload + drain, ms |
|---:|---|---:|---:|---:|
| 280 | scalar | 9.50 | 87.79 | 440.99 |
| 280 | cert | 4.48 | 85.22 | 344.80 |
| 280 | ntfs3 | n/a | 47.07 | 106.05 |
| 1112 | scalar | 29.41 | 118.68 | 425.80 |
| 1112 | cert | 7.49 | 89.47 | 337.62 |
| 1112 | ntfs3 | n/a | 51.52 | 108.10 |

Numbers above are medians, not best runs. On 280 records, paired certificate/scalar **elapsed** ratios were 0.924, 0.833, 0.978. On 1112 records they were **0.694, 1.090, 0.670**: one of three trials was slower, although local admission work dropped from 29.41 to 7.49 ms by the medians. On 1112 records the certificate still took 89.47 ms vs ntfs3's 51.52 ms (1.74× by ratio of medians; paired ratios 1.853, 1.942, 1.544). No streaming-speed claim. Cached block reads did not need six separate physical disk passes: the savings are in repeated parsing/validation work, not terabytes of avoided I/O.

For both file-system densities, each RoadNTFS run submitted 580 KiB and 26 flush operations; stock ntfs3 submitted 288 KiB and 13 flushes. The new path does not change those counts. The additional index candidate is therefore **not** an explanation for, or solution to, the remaining WAL/flush gap on an already-writing inode.

In a separate ordinary VFS test, a fresh proof served all 6 writers on each of two mounts; the 32 acknowledged writes, both true native content-time fields and full 128-MiB images matched expectations outside the private journal. Stock ntfs3 independently remounted read-only and checked all six contents and timestamps after each close. The exact same test repeated with budget=1: the candidate hit E2BIG, admitted all six through the original scalar path on each mount, and passed all 32 writes plus both native remounts. The table contains a separate 216 timed pwrite/fsync iterations across the three variants and two densities.

[Raw matched timings, per-operation latency, counters and native times](matched.json) · [two normal mount cycles and two bounded-fallback cycles](ordinary.json).
