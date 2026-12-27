# Disposable write-back power-loss witnesses

This is external test infrastructure, not a driver option or a benchmark.
Test only on the newly generated regular-file images in cloud QEMU. No host
disk, mount, socket, network service, or root is needed. The adapter binds a
private driver build to the original ownership fixture and instruments **only**
that disposable copy with extra sleep-until-kill markers.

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
  expectations. The post-ACK case also uses stock guest `ntfs3` read-only.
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
python3 -B research/power-cut/ownership_power_gate.py --layout split
```

The control's raw guest `pwrite(O_DIRECT)` and direct readback both complete
before the marker. Without explicit fsync neither written block is stable.
With one fsync between writes, exactly the first block becomes stable.
For the NTFS gate, use optional repeated `--phase` selectors (8, 9, 3,
11, 6), layouts `shared`, `split`, or `both`, and `--report` for a new JSON
summary. Large disk images, binaries and write traces are temporary and
must not be committed. No performance numbers can be inferred while tracing.

## First verified QEMU run

Base `0699b0e`, QEMU 10.0.13 TCG, Linux 7.3.8-arch1-1, split physical
MFT groups, 128 MiB disposable image and one aligned 16 MiB overwrite. One
test invocation checked phases 8/9/3; a second checked 11/6 after narrowing
the phase-11 instrumentation to the new CLEAN generation (not a warm
rewrite of INIT). 18 separate crash-image cold boots matched their oracle.

| Cut | Observed device WRITE/FLUSH | Volatile sectors | Outcome |
|---|---:|---:|---|
| Before DATA fence | 130/1 | 32768 | Old in all four snapshots |
| Before ACTIVE fence | 132/2 | 16 | Old if no ACTIVE copy survives; new with one complete or both |
| Before first HOME fence | 133/3 | 8 | New in drop, all, and both parity subsets |
| Before new CLEAN fence | 136/4 | 16 | New in drop, all, and both parity subsets |
| After VFS fsync ACK | 136/5 | 0 | New; separate stock ntfs3 RO compared both complete files, image unchanged |

The [machine-readable results](ownership-split-verified.json) contain only
counts and phase results. No backing image, executable or payload is included.
