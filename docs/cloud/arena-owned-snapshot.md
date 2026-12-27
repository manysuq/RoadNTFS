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

## Verified results (one shared cloud TCG machine)
167 regular Rust tests passed. Both image-gated tests that normally skip were
run **separately** against native short-name aliases/attribute-list and 16/64 KiB
directory indexes, and both passed (169 tests total across three invocations).
Run `scripts/arena-parser-native-extras.py SUITE_DIR` on the generated suite.
Full 16 MiB post-ACK cut, all three reuse epochs, independent byte checks,
separate latent corruption cases and both midpoint device EIO gates passed.
A mid-WAL physical EIO was not ACKed and preserved old HOME; a mid-HOME
physical EIO after ACK left a replayable valid ACTIVE, restoring new HOME.

Rotating order, five groups, isolated 16 MiB sequential ordinary writes; native
stock driver, same CRC/BIO copied overlay, same CRC/BIO owned overlay. Durations
in ms, tracing and counter instrumentation disabled during timing:

| group | mode | accept | fsync | drain | total |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | native | 61.216 | 58.819 | 32.368 | 152.403 |
| 1 | sliced | 139.856 | 276.247 | 247.907 | 664.010 |
| 1 | owned | 48.050 | 148.102 | 188.850 | 385.003 |
| 2 | sliced | 38.344 | 204.422 | 214.937 | 457.703 |
| 2 | owned | 60.255 | 185.962 | 205.698 | 451.915 |
| 2 | native | 67.236 | 50.215 | 16.097 | 133.547 |
| 3 | owned | 41.944 | 177.647 | 149.587 | 369.178 |
| 3 | native | 40.159 | 53.735 | 23.711 | 117.605 |
| 3 | sliced | 42.848 | 165.150 | 149.210 | 357.208 |
| 4 | native | 43.432 | 51.948 | 15.977 | 111.357 |
| 4 | sliced | 43.777 | 218.819 | 261.122 | 523.718 |
| 4 | owned | 79.911 | 195.934 | 269.959 | 545.803 |
| 5 | sliced | 98.714 | 204.574 | 250.599 | 553.887 |
| 5 | owned | 45.399 | 160.350 | 199.751 | 405.500 |
| 5 | native | 52.563 | 66.005 | 28.217 | 146.785 |

Native/owned separate medians: acceptance 52.56/48.05 ms; fsync 53.73/177.65
ms; drain 23.71/199.75 ms; total 133.55/405.50 ms. Median **paired** owned/native
ratios were 0.896/3.306/7.079/3.139 respectively. Against the identically
checksummed copied overlay, owned/copy ratios were 0.979/0.895/0.957/0.987:
the removed copy and CRC pass did not supply near-native full-lifecycle time.
With only five contended TCG groups these ratios are descriptive, not a
claim about physical hardware, all modes, or a statistically established 1.3%.

Independent, untimed guest /proc/diskstats (512-byte accounting sectors) from
just after mount until final umount, single private vda, zero measured read sectors:

| mode | through ACK: sectors / writes / flushes | after ACK: sectors / writes / flushes |
| --- | ---: | ---: |
| native ntfs3 | 32784 / 7 / 1 | 0 / 1 / 1 |
| copied full-data WAL | 32920 / 36 / 2 | 32776 / 35 / 2 |
| immutable full-data WAL | 32920 / 36 / 2 | 32776 / 35 / 2 |

This is 16.008 MiB vs 32.078 MiB across the virtual guest device, not SSD NAND
telemetry. The snapshot removes *RAM* duplication but cannot avoid the second
physical data placement. Eliminating the latter requires a different ownership
or recovery design; the separate native-mapping experiment addresses that.
Reproduce with `python3 scripts/arena-physical-budget.py SEED`.
