# Durable indexed nonresident unlink compared to stock ntfs3

Final functional commit `1d77e0b`; **no algorithm change** in this test
commit. Measurements are for the existing serial private-journal path
(KIND58), not opt-in allocation batching. Stock kernel `ntfs3` is the
comparison, not ntfs-3g or FUSE.

## Method

- Same Arch Linux `7.3.8-arch1-1` QEMU guest, 2 vCPU/768 MiB, host CPU
  affinity 8–9, default TCG, no network, identical raw virtual disk
  (`cache=none`, 512-byte logical/physical sectors).
- One exact 64 MiB seed prepared using stock ntfs3, with initialized
  ordinary 3-cluster (12,288 B), 8-cluster (32,731 B), and 11-cluster
  (45,056 B) files in an allocated I30 leaf among 80 entries. All have
  the stock canonical POSIX EA tuple. The 11-cluster source is truly
  fragmented `[8725..8734,292]`, relocated to independently proven free
  cluster and verified using native tools. Every trial clones the same
  unchanged journal-initialized seed, independent of all other trials.
- Both writers do identical warm target/sibling verification, enumerate
  all directory entries, call statfs and `syncfs` before timing. Timed
  interval is only `unlink(path)` plus `syncfs(dirfd)`, including both
  syscalls' elapsed time. It does not include boot, mount or checking,
  unmount, host-side verification or native remount. Guest per-device
  completed I/O counters from `/proc/diskstats` bracket this interval;
  these are block-layer events, not parser calls.
- Six rounds, all six size/writer combinations per round in reproducibly
  randomized order (36 total samples). Every sample is retained; no
  outlier exclusion. The prior 2-trial smoke only checked the runner and
  is **not** included in the reported statistics.
- Both after writing and on fresh stock ntfs3 RO remount, target missing,
  all other 79 entries exact, unrelated mapped sibling content exact,
  stock allocation count increased by precisely N clusters. Every
  sample additionally independently verifies raw NTFS allocation bitmap,
  FILE/MFT retirement, name and data. For Rust, compare the entire
  non-journal volume byte-for-byte against independently reconstructed
  committed picture. For native, do not demand the same physical
  metadata bytes as our custom private journal; verify the same logical
  operation and exact released allocations. Every sample passed.

Reproduce: `RNTFS_CPUSET=8-9 python3 -u scripts/index-nr-unlink-bench.py`.
The script creates only temporary regular images in its own local checkout,
checks seed SHA and disk reserve each sample, and deletes verified copies.
After running again choose a fresh `--output ...csv` filename. Raw CSV:
`results/index-nr-unlink-benchmark.csv`; serial check/summary extraction:
`results/index-nr-unlink-benchmark.txt` (36/36 independent verifications).

## Results

Wall-clock milliseconds within guest; median (min–max), 6 samples each.

| Clusters | Rust unlink+syncfs | Native ntfs3 unlink+syncfs | Rust slowdown ratio |
|---:|---:|---:|---:|
| 3 | 48.444 (46.964–48.873) | 6.614 (6.472–7.007) | 7.32× |
| 8 | 54.344 (53.319–56.496) | 6.786 (6.482–7.108) | 8.01× |
| 11 (fragmented) | 56.903 (55.795–58.156) | 6.631 (6.429–7.353) | 8.58× |

Median guest completed read I/O / write I/O / sectors written / flush I/O:

| Clusters | Rust | Native ntfs3 |
|---:|---:|---:|
| 3 | 3 / 35 / 200 / 10 | 0 / 10 / 72 / 1 |
| 8 | 7 / 45 / 280 / 10 | 0 / 10 / 72 / 1 |
| 11 | 11 / 51 / 328 / 10 | 0 / 10 / 72 / 1 |

Rust `unlink` portion median 45.142 / 50.930 / 53.633 ms, versus native
3.071 / 3.224 / 3.188 ms. Median `syncfs` portion 3.305 / 3.315 / 3.279
ms vs native 3.555 / 3.483 / 3.468 ms. These are medians of separate
components and do not necessarily sum to median total.

**Conclusion:** stock ntfs3 is decisively faster for these warm durable
unlinks, not just marginally. The private prototype transaction records
complete old/new physical pictures including DATA witnesses and performs
many ordered durability barriers. That explains its larger measured I/O
volume and flush counts, without claiming native NTFS and custom undo-log
internals have identical crash-recovery semantics. Both used the same
application-level durability call; no safety barrier was disabled to
improve a number. This test neither establishes Windows compatibility
nor a production reliability or performance claim. The operation remains
narrow and experimental; actual user data was never touched.
