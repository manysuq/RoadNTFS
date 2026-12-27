# Disposable write-back power-loss witnesses

This is external test infrastructure, not a driver option or a benchmark.
Test only on the newly generated regular-file images in cloud QEMU. No host
disk, mount, socket, network service, or root is needed. The adapter binds a
private driver build to the typed ledger fixture and instruments **only**
that disposable copy to verify device cache attributes; its existing pause markers are reused.

## What this checks

A normal QEMU process kill leaves writes visible in its backing image, even
if the guest never requested a flush. That image cannot distinguish completed
volatile writes from stable ones. Here we log the actual serial test guest's
mutations with QEMU `blklogwrites` and independently reconstruct snapshots:
start at the initial stable seed; a guest FLUSH makes preceding completed
writes stable; any latest unflushed 512-byte sector may be discarded, or
retained in an explicit subset. Cold QEMU boots consume the reconstructed
images, not the backing image from the killed process.

* Guest sets and verifies **write back** and **no FUA** via virtio-blk's queue
  attributes. The selected markers pause after synchronous requests return,
  before issuing the next mutation. The checked protocol has no concurrent
  mutating thread; one concurrent reader is expected.
* On every capture, fully replayed writes must match the complete actual QEMU
  backing image byte-for-byte, and the recovered logical data, raw MFT
  groups/bystanders, and NTFS allocation bitmap must match independent
  expectations. The optional post-ACK case also uses stock guest `ntfs3` read-only.
* QEMU log and device are **different freshly created files**. Set
  `log-super-update-interval=1` so the final unflushed session records are
  discoverable. This flushes the **log**, not the device data node. The
  separate negative and positive controls show physical device log records
  of 0 vs 1 FLUSH with identical direct guest data requests.
* Lost unacknowledged writes may restore old data. If a valid ACTIVE replica
  survives after its data fence, recovery may complete the new value even
  before VFS acknowledgment. After acknowledged fsync, the whole new value
  must survive with no optional tail.

[QEMU 10.0.13 blklogwrites](https://github.com/qemu/qemu/blob/v10.0.13/block/blklogwrites.c)
logs after the underlying call, but can include failed operations and does
not report FUA on normal pwrite. The selected success-only, paused guest
boundaries and complete live-image cross-check are required. The Python FUA
rule is separately unit-tested but actual QEMU capture refuses FUA records
and requires guest FUA disabled. Do **not** use it to qualify FUA, async
completion ordering, hardware caches, real torn sectors smaller than 512
bytes, multiple writes persisting in a different order within one sector,
concurrent/multi-queue mutation, error-returning FLUSH, or arbitrary
machine-power loss. The new tests sample sector subsets and are not an
exhaustive proof. A private UNIX NBD alternative was not used because this
cloud environment does not permit creating the socket.

## Reproduce

Use the same non-root Linux/QEMU/NTFS fixture and matching guest compiler and
headers as `../ownership-swap/guest_swap_gate.py`. The control also needs a
matching `RNTFS_KERNEL_IMAGE` (same Arch guest used by the kernel test).
On cloud use the existing SDK activation for QEMU, ntfs-3g, zstd, matching
Rust and pahole; add its objtool libraries to `LD_LIBRARY_PATH`.

```sh
python3 -B research/power-cut/test_power_trace.py -v
RNTFS_POWER_VM_CONTROL=1 python3 -B research/power-cut/test_power_trace.py -v
python3 -B research/power-cut/typed_power_gate.py --layout split
```

The control's raw guest `pwrite(O_DIRECT)` and direct readback both complete
before the marker. Without explicit fsync neither written block is stable.
With one fsync between writes, exactly the first block becomes stable.
For the NTFS gate, use optional repeated `--phase` selectors (3, 4, 5, 9, 10, 6), layouts `shared`, `split`, or `both`, and `--report` for a new JSON
summary. Large disk images, binaries and write traces are temporary and
must not be committed. No performance numbers can be inferred while tracing.

## First verified typed ledger run

Base `326bd05`, QEMU 10.0.13 TCG, Linux 7.3.8-arch1-1, two separate
4 KiB MFT HOME blocks and 16 MiB DATA. Six actual captured guest cuts
produced 14 independently checked cold recoveries. Exact NTFS allocation
metadata, both native dirty flags, target/reservation, and unrelated bytes
matched. A separate stock ntfs3 RW boot refused the stable dirty ACTIVE
image without any byte changing. Stock ntfs3 RO could read both complete
files after the post-fsync reconstructed image was recovered.

| Cut | Observed device WRITE/FLUSH | Volatile sectors | Outcome |
|---|---:|---:|---|
| GUARD and DATA durable, before ACTIVE | 4109/4 | 0 | Old |
| ACTIVE durable, before HOME | 4111/5 | 0 | New |
| First HOME completed, before fence | 4112/5 | 8 | New in drop, all, and three subset variants |
| CLEAN_NEW durable, before native dirty clear | 4115/7 | 0 | New |
| Primary native dirty clear completed, before mirror/fence | 4116/7 | 8 | New in drop, all, and three subset variants |
| After VFS fsync ACK | 4117/8 | 0 | New |

Each of the two torn checks explicitly retained exactly one genuinely changed
512-byte sector in its 4 KiB request. The
[machine-readable results](typed-split-verified.json) contain only counts
and outcomes. This qualifies the bounded synchronous ledger, not the
separate buffered/async driver, any Windows mount behavior, or physical SSD
failure guarantees.
