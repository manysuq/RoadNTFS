# A generic durable DATA publish spanning two independently owned NTFS files

This is a separate laboratory build of the root Rust/C DATA writer, **not** the compact S/F writer. The two subjects here are two ordinary preallocated 16 MiB NTFS files on the same synthetic mounted device. A normal buffered pwrite need not be durable; each caller's fsync waits for successful grouped publication. It is not a two-file userspace atomic-commit API.

The experimental module uses a new private arena v2 magic/version. Its records are canonical by native file number, then by a single sequence and monotonically non-overlapping offsets within that inode. Cold decoding resolves and independently verifies each native owner and every recorded physical plan on that volume; it cannot presume that a plan for file A applies to B. It intentionally does not import a v1 nonempty journal. Existing source driver and the stock ntfs3 comparison are not modified.

* Group only a final, already-captured WB_SYNC_ALL tail, one complete initialized member for each independent inode, at most 32 full 4 KiB folios/member. Retain the original references and copy bytes before releasing the mount's writeback workspace; userspace buffers, incomplete folios, and callback stack objects never outlive their owners.
* The publication leader rechecks the mount and both native plans under the writer lock. All aggregate physical destinations must be different and the descriptor must fit. Original completion remains tied to the grouped durable result, not acceptance into a queue. Members outside these conditions follow ordinary single-file writeback. A bounded nominal wait of 3 ms permits a partner to arrive; the clock and scheduler can extend actual latency. No async-performance promise for an isolated caller.
* This protocol qualifies only overwrite of fixed initialized DATA. It does not update native SI modify/change times automatically, extend files, allocate new clusters, atomically rename or guarantee behavior on an arbitrary disk or after device power loss. Reboot after a successful clean close and a natively verified final file are not tests of power failure.

## Independently checked ordinary path

Two pthreads, real distinct inode numbers and O_RDWR fds, 24 x 16 KiB writes/file. Each pair starts in parallel and aligns before fsync. In the checking run, each successful call is followed by DONTNEED and fresh pread comparison. Both fds close and the filesystem unmounts. All 48 members and all 192 dirty pages were accounted for: on the checked run 24 joint publications completed, no error, 96 guest block flushes. Another ordinary run paired 23/24; batching is an opportunity, not an API guarantee.

A separate host read of both complete 16 MiB files matched SHA256 546223333c194466df37da0383cb5dc7a4b111a83a8f0dcd9da3b833af39605c and 9f0ba0348f56e753bdcd44c844c0cfa5221b2b20d5623f79945ab2d9f9f6e7ca. The complete 128 MiB native image matched the two independently generated DATA changes and the **only** uninspected private span was the preallocated arena itself. The allocation bitmap was separately verified. A fresh stock ntfs3 read-only guest read and checked both logical files; the entire before/after image stayed identical. No trace under device power loss was run. Run ordinary.py with the project's pinned QEMU/kernel SDK; --bench runs rotated matched triples with fresh image copies and omits the per-epoch reads from the timed workload.


## Matched timings: useful grouping, not a latency win

Three rotated triples on copies of the same prepared image. All 432 application latencies, including user-thread rendezvous, are in [the raw results](paired-dual-24x16k.json). Each measured guest ends only after both file descriptors and the filesystem have closed.

| Same two-worker test, through last unmount | No grouping, same v2 module | Group, nominal 3 ms | Stock ntfs3 |
|---|---:|---:|---:|
| Total elapsed median | 632.5 ms | 817.3 ms | 283.3 ms |
| Device writes | 2,112 KiB | 1,824–1,836 KiB | 1,068–1,072 KiB |
| Device flushes | 192 | 96–100 | 49 |
| Sessions paired out of 24 rounds | 0 | 23, 24, 24 | n/a |

Group/no-group paired wall times: **1.779, 1.419, 1.194×**; slower in each round despite fewer flushes. Group/stock: **3.181, 1.060, 2.666×**, median **2.666× longer**. This qualifies combined publication, not a default performance policy. It does not show how a lone fsync fares, or what happens when two applications submit independently rather than with the artificial barrier. Those are different tests. On this cloud TCG host time is noisier than guest counters.
