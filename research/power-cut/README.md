# Mirrored fixed-home arena v2: write-back crash evidence

Source-only QEMU test adapter. Core recorder and independent persistence
model are the same as the ownership test in [draft PR #12](https://github.com/manysuq/RoadNTFS/pull/12).
Use a native-generated **regular synthetic seed** from
`scripts/arena-stream-seed.py` with `RNTFS_ARENA_MIRROR=1`. Its immutable
SHA, private anchor geometry, owner run and original target bytes are
checked before QEMU. The actual driver tree is never modified: hook
instrumentation is isolated to one temporary source/build copy and all
writable devices and snapshots are new regular files.

```sh
# Matching kernel and SDK, as used for docs/cloud/arena-mirrored-controls.md.
# If regenerating the synthetic seed, honor the existing free-space guard.
RNTFS_ARENA_MIRROR=1 python3 -B scripts/arena-stream-seed.py
python3 -B research/power-cut/arena_power_gate.py /path/to/arena-native-seed-XXX/volume.img
```

The test demands a write-back, non-FUA virtio-blk device in the guest and
actual observed WRITE/FLUSH records at synchronous/quiescent boundaries.
It verifies the complete live log reproduction against QEMU's backing image
before constructing a different counterfactual stable-only or selected
512-byte-sector-retention image. The separate known-good barrier and
missing-barrier control guests in PR #12 established that guest-observed
write completion is not confused with durability. All capture hooks are
test-only pauses; they do not upgrade IO ordering or add a fence. Replayed
volumes have exact bytes outside the checked private anchor and target DATA,
including MFT, allocation bitmap, bystander logical bytes and physical EOF
slack. The post-fsync case also boots a separate stock-only read-only guest.

One ordinary **16 MiB file overwrite**, 128 journal **members**, 4096 pages,
one inode owner, mirrored private format. The cuts sample pre-WAL fence,
pre-ACTIVE fence, pre-HOME fence and post-VFS fsync with HOME still old. They
are not arbitrary asynchronous in-flight cuts, hardware power-loss tests
or proofs of FUA, multi-inode workloads, Windows compatibility, or
production readiness. Nothing here is a timing comparison. An observation
uses QEMU 10.0.13 blklogwrites and its success-only logged operations;
the underlying QEMU driver cannot independently record forwarded FUA
for a normal pwrite. No real device, TCP/UNIX socket, driver installation,
or host mount is part of the test.

Optional repeated `--phase` selectors: 1, 2, 3, 6.
Use `--report` for a new JSON result file; do not commit guest images,
archives, or raw block traces.

## First verified mirrored-v2 run

Base `79f2add`, QEMU 10.0.13 TCG, Linux 7.3.8-arch1-1, fresh
native 128 MiB regular synthetic seed. Four actual trace cuts yielded
14 independently checked cold reconstructed boots.

| Cut | Observed device WRITE/FLUSH | Volatile sectors | Outcome |
|---|---:|---:|---|
| Before WAL payload fence | 37/2 | 32912 | Old in all four snapshots |
| Before ACTIVE publication fence | 39/3 | 16 | Old if no complete ACTIVE survives; new with one complete or both |
| After VFS fsync with HOME still old | 39/4 | 0 | New after cold replay; independent stock ntfs3 RO 16 MiB exact |
| Before HOME fence, after VFS fsync | 71/4 | 32768 | New in drop, all, and both parity subsets |

The [machine-readable results](arena-v2-verified.json) contain only counts
and outcomes. The old-HOME post-ACK image really contained the complete
stable 128-member/4096-page WAL, not already checkpointed user data. No
modified driver sources, backing image, executable or payload is included
in this commit.
