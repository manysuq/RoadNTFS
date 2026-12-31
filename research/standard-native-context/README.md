# Separate native Linux NTFS context (not a change to RoadNTFS)

Exact previous RoadNTFS `b4721a5` opt-in NORMAL Standard stage (read window128; direct DATA sink for write) compared with both signed native kernel modules in the already qualified Arch Linux 7.3.8 QEMU lab: `ntfs3` (fs/ntfs3) and `ntfs` (fs/ntfs). Not NTFS-3G/FUSE. Both modules present in signed kernel (`CONFIG_NTFS3_FS=m`, `CONFIG_NTFS_FS=m`); newer ntfs has no external kernel-module dependency and accepts iocharset=utf8 per [pinned Linux source](https://raw.githubusercontent.com/gregkh/linux/v7.3.8/fs/ntfs/super.c). Guest loads exact nls_utf8 and selected module, no downloaded code execution. Road unchanged, no default change, no real device.

Exact uncompressed module SHA256:
- Road `92cf8f6d012364f77468565639b71bad08c0f75a7452d71d1511016925d54efc`
- ntfs3 `a60e0cbc2451d776dd68ba785f37690edac80d84c9212c2a268547e8ff371c40`
- ntfs `086978010902cc721d4c695d0eea17dc5db963043ab55636c03cbfc2f3425187`

54/54 verified rows (6 smoke separate, 24 matched read, 24 matched write). Two repetitions per density/workload/driver; counterbalanced ordering, fresh identical synthetic 128MiB seed clones, identical syscall sizes/order/cache advice/fsync boundaries. The native stock branches retain their own metadata changes and durability behavior, not equivalent strict guarantees. No combined pooling of smoke with matrix. All 24 timed read rows exact and whole image unchanged, Road zero DATA ACK; both stock writers verified exact user DATA, reserved stream, $Bitmap, protected fixture control, native read-only re-open. Road writes additionally whole-image exact and Standard reopen independent checks, 72 checked Road batches (g128 4×2, g8 4×16; smoke another2). No power cut.

## Read medians, milliseconds

| density/workload | Road cold | ntfs3 cold | ntfs cold | Road warm | ntfs3 warm | ntfs warm |
|---|---:|---:|---:|---:|---:|---:|
| sparse sequential 16MiB | 74.78 | 66.33 | 79.70 | 23.92 | 26.43 | 27.21 |
| dense sequential 16MiB | 74.73 | 77.49 | 94.70 | 23.50 | 26.30 | 27.65 |
| sparse 256 random 4K (1MiB) | 66.72 | 46.56 | 52.65 | 2.17 | 1.82 | 1.90 |
| dense 256 random 4K (1MiB) | 71.77 | 59.00 | 56.24 | 2.07 | 2.16 | 1.87 |

Road's cold sequential w128 is competitive in this limited synthetic dataset; cold random remains slower. Warm sequential copies competitive, not universal parity. Timing excludes mount/open; those and actual sectors/CPU are preserved in raw/compact results.

## Write medians, milliseconds

128 aligned 128KiB pwrite calls (16MiB), g128 one application fsync, g8 fsync after each 1MiB; warm phase includes pwrite/fsync/drain.

| density/group | Road warm | ntfs3 warm | ntfs warm | Road pwrite sum | ntfs3 pwrite sum | ntfs pwrite sum |
|---|---:|---:|---:|---:|---:|---:|
| sparse g128 | 120.93 | 92.44 | 99.54 | 77.79 | 62.25 | 63.84 |
| dense g128 | 136.00 | 96.09 | 107.18 | 93.35 | 61.27 | 63.92 |
| sparse g8 | 138.74 | 130.73 | 120.00 | 79.56 | 71.15 | 64.21 |
| dense g8 | 181.10 | 108.61 | 118.54 | 115.85 | 62.03 | 62.82 |

Actual device flush counts each g128: Road 2, ntfs3 2, ntfs 3. Each g8: Road 16, ntfs3 17, ntfs 18. Same application sync calls != same internal flush count or metadata journal/persistence contract. In this small matched contextual matrix Road does not match native write medians; the previously diagnosed VFS order-0 allocation/acceptance is the actionable next bottleneck. Do not mix with other contemporaneous matrices or infer NVMe speeds from QEMU.

Compact results SHA256 `ffa86695b8bfcec2f07cad185c70ef8fc4f8c763fa9056933305deee64a60a24`; full raw logs including per-call timings archive SHA256 `acae85a996eba456b7c4c2d871fbd579432187461de932bae8461f4a6e6569e5`, 110536 bytes. This contextual comparator complements rather than replaces the earlier ntfs3 exact matched benchmarks.
