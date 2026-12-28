# Larger bounded S windows, with native SI

This is an isolated source experiment derived from #46, not a production
module. Default staging remains 256 pages (1 MiB). For a registered synthetic
fixture with a larger already allocated reserve, explicitly permitting up
to 2048 pages (8 MiB) can reduce the number of DATA/metadata publications
for a large contiguous dirty range. Existing actual native origin validators,
relative ownership grammar, canonical runlist and extent limits,
checksums, DATA-before-decision ordering, and final clean drain are retained.
The new bound is enforced independently on the registered shape, decoded
native FILEs, Rust geometry, and C staged capacity. Actual physical
reservation increases from 1 to 8 MiB, and the per-mount staging allocation
can grow correspondingly. That disk/working-memory cost is not free.

The effect is on large contiguous fsync boundaries; many small fsyncs do not
magically combine. It does not change semantics of an unsupported extent
shape or offer an atomic whole-large-fsync promise. No interrupted-write
test, real device, host mount or deployment is included.

Proposed comparison: same fragmented 16-MiB target and same preallocated
8-MiB reserve; 128 x 128 KiB buffered writes and a single fsync. Compare
same S binary with 1-MiB vs 8-MiB staging, generic F with native SI, and
stock ntfs3. All initial user DATA, LCNs and SI will be matched; only F's
private arena enrollment requires its usual distinct setup outside timing.


## Native matrix: fewer decisions, not a robust time improvement

Actual same S binary with the two bounds, and an independently built
unchanged F full-DATA v4 module from the pinned #47 source exporter
(in the #49 archive), and stock ntfs3, all using the same guest program.
All start from one synthetic fragmented 16-MiB target and 8-MiB reserve.
Both S variants and stock have identical native starting bytes. F prepares
its physically preallocated standby file by its usual ordinary rename
and initializer before timing, preserving that inode/runlist, both DATA
files' actual mappings, SI, and allocation bitmap. Both private allocations
exist in every seed; S is not secretly benchmarked on a simpler disk.

The one-fsync profile has 4 rotated orders for four variants. Every run
writes 128 × 128 KiB and fsyncs once before final close/unmount. Additional
one-MiB-fsync profile is a single control run per variant, *not a timing
series*. All 20 runs (2560 successful pwrite, 80 fsync) verify actual
whole target and reserve bytes, their native FILE mappings, mtime/ctime,
unchanged unrelated SI fields and $Bitmap. The final image per S or F
variant/profile is read and stamped again in a separate stock ntfs3
read-only boot (six native remounts).

| 16 MiB, one fsync | Warm elapsed median, ms | Cold elapsed median, ms | Bytes written, KiB | Flushes | S decisions |
|---|---:|---:|---:|---:|---:|
| S1 | 404.83 | 739.49 | 16560 | 38 | 16 |
| S8 | 392.75 | 757.48 | 16448 | 10 | 2 |
| F | 885.16 | 1079.65 | 32868 | 6 | n/a |
| stock | 185.21 | 234.27 | 16392 | 2 | n/a |

Real S8 decisions are two contiguous 2048-page batches vs sixteen
256-page batches for S1: 38→10 flushes (−73.7%), with DATA bytes
written only once. Paired elapsed S8/S1 is **0.863, 1.307, 1.088,
0.851×**; median pair ratio 0.975×. The timing advantage is therefore
not consistently demonstrated, despite the real reduction in publication
work. S8 is consistently faster than F in these bulk runs (S8/F
0.426, 0.631, 0.472, 0.365×) but that is a comparison between different
private DATA durability protocols and two distinct binaries. S8/stock
is 1.959, 3.337, 2.179, 1.590×. It does not establish a general
near-ntfs3 result.

The 16-fsync control produced the same sixteen S decisions and
16,560 KiB / 38 flushes **for each** S implementation; stock paid
16,512 KiB / 17 and F paid 33,092 KiB / 34. Making the reserve bigger
cannot combine already separate application fsync boundaries. The
still-expensive S cold check reads 33,368 sectors (strict native/content
validation), compared with 448 sectors for stock. Already investigated
#46 extent-wave submission and native run proof did not yield consistent
time gains. #34 already demonstrated a compact S/F shared epoch with a
256-KiB reserve; it must still share a logical checksum and correctly
serialized layout, rather than silently switching between these separate
binaries. This candidate neither ships that unified architecture nor
weakens its previous checks. Its larger scratch allocation is optional
and should not become a default based on these timings alone.

[Full matched matrix](matched.json), including actual origin runs,
module identities, initial SHA256, per-call latency and all native checks.


Two separate correctness-only cycles used fresh synthetic fixtures and the
same two settings. Each performed another 128 writes and a single fsync,
unmounted, independently read all bytes and both native SI timestamps in
stock ntfs3, then freshly mounted RoadNTFS itself without further writes.
Its complete read and live timestamp verification passed, and the entire
128-MiB image was byte-for-byte unchanged after the ordinary no-edit
RoadNTFS mount/unmount. [Clean-cycle witnesses](clean.json).

Reproduce using isolated paths:

    python3 research/s-wide-epoch/wide.py --out /absolute/new/build/s-wide
    make -C "$RK_SWAP_MODULES/build" M=/absolute/new/build/s-wide RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" modules
    # F is the reviewed v4-lab-module target from exact #49 archive (or #47 same exporter).
    python3 research/s-wide-epoch/matrix.py --s-module /absolute/new/build/s-wide/rust_ntfs.ko --f-module /absolute/verified/build/roadntfs-v4/rust_ntfs.ko
    python3 research/s-wide-epoch/matrix.py --s-module /absolute/new/build/s-wide/rust_ntfs.ko --f-module /absolute/verified/build/roadntfs-v4/rust_ntfs.ko --clean-smoke
