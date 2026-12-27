# Matched guest timing: strict one-copy is not yet a speed win

Five complete alternating pairs in isolated QEMU TCG on Linux 7.3.8. Each fresh identical 128 MiB regular-image clone received **two 16 MiB aligned whole-file pwrite + fsync** operations on the same existing file, then close + unmount. Ordered pairs NS/SN/NS/SN/NS. The cloud executor disconnected during the sixth pair; it is not included. Priors about write amplification do not predict these timings.

Same non-zero high-entropy inputs, same split physical MFT groups, same kernel, virtio-blk cache=none (512 B logical, 4 KiB physical), 2 vCPUs and 512 MiB guest. No concurrent user readers, no timed data generation or correctness reads; timed with the guest's monotonic raw clock. Same initrd content apart from mode byte. First target access cold after mount, second overwrite naturally warmer. Each run verified both logical files and the entire native allocation bitmap with independent ntfs-3g tools. RoadNTFS verified the exact MFT groups, both DATA ranges and all unrelated image bytes including neighbors. Native scratch retained the original reserved bytes; prototype scratch intentionally held previous file data, with a consequent privacy boundary. Stock ntfs3 timestamp semantics are not implemented by this lab.

## Raw milliseconds
| Pair | Driver | write1 | fsync1 | write2 | fsync2 | close+umount |
|---|---|---:|---:|---:|---:|---:|
| 1 | ntfs3 | 109.554 | 33.167 | 50.845 | 20.651 | 22.626 |
| 1 | one-copy | 1058.246 | 1.898 | 822.038 | 0.472 | 87.235 |
| 2 | one-copy | 924.566 | 0.774 | 826.253 | 0.546 | 99.868 |
| 2 | ntfs3 | 109.601 | 103.545 | 54.842 | 31.728 | 23.965 |
| 3 | ntfs3 | 104.217 | 65.771 | 51.749 | 19.079 | 15.442 |
| 3 | one-copy | 645.982 | 0.466 | 737.515 | 0.352 | 62.446 |
| 4 | one-copy | 934.344 | 0.490 | 748.233 | 0.249 | 93.201 |
| 4 | ntfs3 | 101.205 | 56.267 | 49.092 | 19.006 | 16.420 |
| 5 | ntfs3 | 110.036 | 63.419 | 67.008 | 19.648 | 15.830 |
| 5 | one-copy | 796.515 | 0.547 | 615.533 | 0.192 | 78.396 |

Median of paired ratios (prototype/native): **4.60× durable first write, 10.42× durable second, 5.72× total including drain**. The prototype already persists DATA, authenticated decisions and metadata inside pwrite, so its tiny fsync is not a speedup. Actual guest-device writes per overwrite: **32,832 sectors (16.03125 MiB)** for the guarded one-copy path; **32,784 (16.0078125 MiB)** native. Both drains had zero written sectors, not zero CPU/flush time.

This is a fixed fixture with two whole overwrites, not the 128 × 128 KiB buffered WAL benchmark. No claim about broad throughput, physical NAND, power loss, production or Windows. The source currently synchronously writes each 4 KiB DATA buffer individually; that and repeated per-op admission are the next candidates for isolated gated comparisons. Do not remove post-ACK validation or barrier ordering to improve a number.

Reproduce with guest_swap_timing.py --pairs 6, using the same cloud SDK paths as guest_swap_gate.py and independently signed Linux kernel modules. The program accepts no existing disk or real block device.
