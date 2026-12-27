# Qualified scratch DATA batching (fixture kernel only)

The earlier whole-overwrite prototype issued and waited on one synchronous 4 KiB scratch write 4,096 times per 16 MiB. This experiment reuses the bounded buffer-head run primitive already present in RoadNTFS. The checked single scratch run is emitted as **128 × 128 KiB completion groups**. The kernel gathers the 32 target buffers, rejects dirty/invalid targets, locks them in ascending physical order, submits in a block plug and waits for every completion. A plug is not a transaction and no individual device merge is assumed. The subsequent DATA flush, dual ACTIVE decision, MFT home update(s) and CLEAN ordering are unchanged. Metadata/selector requests never share a DATA group. This changes neither logical NTFS layout nor the two guarded MFT mutations or fixture-only limitations.

### Failure gates run on actual disposable guests
* guest_swap_batch_eio.py injects one real QEMU blkdebug failure in the middle of the preallocated 16 MiB scratch data. The VFS pwrite returned -1/EIO with no ACK. At least the first scratch 4 KiB reached storage, the failed sector retained its old value and the tail stayed old. Target, both MFT groups, all controls and all bytes not belonging to scratch matched the seed. A fresh kernel remount selected the previous clean state and the native target/bitmap matched. No retries on uncertain completion.
* guest_swap_gate.py ran both one-group and split-group MFT fixtures: 14 actual guest process terminations including two cuts during previous replay; four selected-data/descriptor refusals before mutation; single-ACTIVE/post-ACK-CLEAN replica failure; explicit 512 B torn metadata; two stock ntfs3 clean handoffs. Actual DATA sector counts stayed unchanged at 32,824/32,832 sectors per 16 MiB overwrite respectively. The scratch tail is deliberately allowed to change before decision; this is private reservation state, not protected user contents.
* Source-only, ordinary fresh regular images, original source and host mounts not touched. Power-cut model is virtual device with honest flush, no Windows or media-level durability claims. Hidden reservation and native privacy limitations remain.

### Matched timing
guest_swap_timing.py --triples --pairs 6 rebuilds the exact original per-4KiB header (pinned SHA-256 from the earlier gated commit) and the candidate against the same seed and source, includes both modules and native in each trial's initrd, and rotates all six driver permutations. Compare durable pwrite+fsync and combined close/umount, never fsync alone. Report the observed timing separately from the crash gates.

## Completed six matched triples
18 independently verified, freshly booted runs. Rotated all six permutations. QEMU TCG, shared cloud CPU also used by a separate correctness experiment; guest timings are noisy. Do not extrapolate to physical hardware. Following are **medians of within-triple elapsed-time ratios**, not a ratio of unpaired bests.

| elapsed ratio | durable write 1 | durable write 2 | total with drain |
|---|---:|---:|---:|
| batch/native | 1.923× | 3.488× | 2.822× |
| batch/serial | 0.315× | 0.381× | 0.367× |
| serial/native | 6.246× | 10.402× | 7.507× |

Guest block-device counters through each 16 MiB overwrite (requests/flushes exclude mount; distinct from sectors and NAND writes):
* ntfs3: [(32784, 32784, 0, 7, 7, 1, 1, 1, 1)] (sectors 1/2/drain, completed writes 1/2/drain, completed flushes 1/2/drain).
* Serial one-copy: [(32832, 32832, 0, 4111, 4111, 0, 7, 7, 0)] (sectors 1/2/drain, completed writes 1/2/drain, completed flushes 1/2/drain).
* Batched one-copy: [(32832, 32832, 0, 143, 143, 0, 7, 7, 0)] (sectors 1/2/drain, completed writes 1/2/drain, completed flushes 1/2/drain).

Raw guest milliseconds, boot/mount and correctness checks excluded.
| Triple | Driver | write1 | fsync1 | write2 | fsync2 | close+umount |
|---|---|---:|---:|---:|---:|---:|
| 1 | native | 107.328 | 54.826 | 81.658 | 19.698 | 18.190 |
| 1 | serial | 1377.327 | 1.764 | 1548.795 | 0.263 | 142.403 |
| 1 | batch | 221.333 | 0.673 | 226.866 | 0.230 | 77.118 |
| 2 | serial | 1241.664 | 0.844 | 846.950 | 4.125 | 121.440 |
| 2 | batch | 298.299 | 1.079 | 343.111 | 0.816 | 123.946 |
| 2 | native | 156.870 | 67.546 | 82.145 | 30.528 | 16.915 |
| 3 | batch | 320.390 | 1.137 | 483.627 | 0.482 | 139.637 |
| 3 | native | 111.202 | 51.672 | 60.362 | 30.604 | 15.325 |
| 3 | serial | 861.887 | 0.558 | 774.753 | 0.279 | 98.169 |
| 4 | native | 157.477 | 73.149 | 77.396 | 36.247 | 26.935 |
| 4 | batch | 529.398 | 0.955 | 444.997 | 0.990 | 116.894 |
| 4 | serial | 1581.719 | 0.962 | 1467.849 | 0.477 | 131.337 |
| 5 | batch | 293.287 | 3.708 | 434.727 | 0.433 | 106.245 |
| 5 | serial | 1003.726 | 1.012 | 944.538 | 0.986 | 109.113 |
| 5 | native | 106.936 | 51.646 | 56.070 | 20.896 | 20.510 |
| 6 | serial | 867.626 | 2.177 | 879.252 | 0.355 | 132.655 |
| 6 | native | 101.717 | 39.589 | 77.178 | 29.456 | 22.019 |
| 6 | batch | 313.022 | 2.529 | 313.930 | 0.376 | 98.610 |

Both experimental variants commit the data and redo-protected mapping before pwrite returns, unlike stock buffered ntfs3; comparing fsync alone would reverse the real conclusion. They also reserve old user data, do not implement general native metadata/timestamps, and do not support general mixed-mode inode mutation. The actual number of block requests fell without weakening the seven observed flushes.

### Separate, traced diagnosis (not part of the 18 timing runs)
guest_swap_profile.py boots a fresh ordinary image and enables Linux tracefs function profiling for the two real writes only; it checks final images independently. In one traced run, 256 rntfs_write_disk_batch calls totaled ~459 ms across two guest CPUs; 14 blkdev_issue_flush calls totaled ~10 ms. The two instrumented writes+fsync together took ~787 ms. These are inclusive, potentially nested and instrumented buckets, not an additive model or untraced timing baseline. Only ftrace-listed kernel symbols are covered: Rust ownership audit and CRC costs cannot be read from missing rows. This points to per-page buffer-head staging/request setup and serial completion groups as the next transport experiment, not deleting durability fences.
