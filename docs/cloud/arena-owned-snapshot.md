# Experimental: immutable stage ownership transfer

Private synthetic lab only; default off. This is a buffered overwrite experiment,
not an alternative filesystem, general NTFS writer or Windows compatibility claim.
No changes to the selector layout, committed bytes or persistence ordering.

## Why
A 16 MiB ordinary-pwrite profile on QEMU TCG, with the phase BIO path, showed
12,293 CRC32C calls totaling ~300 ms. The WAL and HOME device waits were ~24 and
~32 ms; six fences including initialization ~24 ms. Buckets nest and tracing
perturbs timings: don't add them or infer physical media costs. The original
append copied the captured writeback pages into another 16 MiB buffer and
re-checked the per-page CRCs of that distinct destination before publishing it.

## What's different
With read-only module parameter `arena_owned_snapshot=1`, the mount preallocates
two equally sized, individually owned zeroed blocks. A checked Rust immutable
epoch captures one shared slice, derives every member and CRC from validated
subranges of it, then consumes the epoch to submit that very slice. There is
no second source pointer, mutable borrow or caller-selectable skip check on this
type. The copy-based path still checks its destination. On failed publication,
both allocation pointers remain unchanged, and the mount fails closed.
After both fences succeed, the C VFS transfers the allocation to the live overlay
and recycles the former overlay as future staging; the writeback mutex and mount
writer mutex cover the handoff. No folio, BIO or old reader retains a pointer
past synchronous completion. Stage and cache sizes are unchanged. Existing
active HOME and CLEAN are persisted before the next arena can be reused.

Still verified: C/Rust physical run plans, uniqueness, owner, generation, bounds,
EOF slack, all descriptor bytes and page CRCs, overlay cache before HOME,
cold header/payload checks, full on-disk recovery and handoff to stock ntfs3.
No claim against concurrent raw writes into the mounted volume, unordered or
dishonest device flushes, arbitrary RAM faults or post-ACK destruction of the sole
latest ACTIVE selector. That last latent-media case can silently select a prior
CLEAN record; ordinary checksum failure in the committed payload or descriptor
instead refuses mounting with no home writes. The source remains experimental.

## Reproduce
On an isolated SDK matching the exact guest module, use a fresh ordinary
synthetic 128 MiB regular image from `scripts/arena-stream-seed.py`. Never use a
host block device. `RNTFS_ARENA_VARIANT=sliced` selects an *optional*
software CRC-32C implementation (differentially tested against the reference
on word boundaries; `123456789` = e3069283), not a new disk format.
`RNTFS_ARENA_CPU=max` is separate and must also be set for any native comparator.
Trace off is required for comparative timing.

- `scripts/arena-parser-gate.py`: generated native and sparse fixtures, ordinary
  Rust tests and exact copied/immutable durable-wire and error equivalence.
- `RNTFS_ARENA_VARIANT=sliced RNTFS_ARENA_OWNED=1 python3 scripts/arena-cloud-probe.py --mode cut SEED`.
  Repeat for `clean` and `media`.
- `python3 scripts/arena-snapshot-reuse.py SEED`: three fsync epochs. Full stream,
  two discontiguous pages on that stream and a nonaligned EOF update on a second
  file. An already-open reader observes current data after DONTNEED. Kill QEMU
  after fsync, independently derive raw ACTIVE g7, prior CLEAN g6, old HOME,
  WAL postimage including nonzero EOF slack, fresh final CLEAN g8, and read
  both exact files through the stock guest ntfs3 and independent ntfscat.
- `RNTFS_ARENA_OWNED=1 python3 scripts/arena-phase-eio.py SEED`: inject actual
  midpoint blkdebug WAL/HOME failures, not just an in-process fake.
- `python3 scripts/arena-phase-bench.py --snapshot --pairs 5 SEED`: rotate native,
  copied and owned on identical seed clones; both arena variants use the same
  sliced CRC and bounded BIOs. Assert one real handoff vs zero via on-mount
  counters. Distinguish fsync from unmount drain; report every timing.
