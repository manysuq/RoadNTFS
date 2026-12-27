# A fixed-home range under the mixed ownership ledger

**Research fixture, not a production feature.** Extends the typed mixed selector on
`cloud/mixed-recovery-history`. The old single-page fixture stays available,
unchanged by default. This is a separate, deliberately incompatible seed
(`RNGR4K04`). No host block device is used or required.

The question is whether changing the unit of work from a page to a logical
write reduces the cost of the general fixed-home path while keeping the
ownership swap and fixed write under one mapping epoch and one decision root.
One aligned, in-file pwrite can now span 1–4 pages of the currently mapped
existing 16 MiB target. Every page is opened through its logical mapping.
It is **not** four independently acknowledged writes glued into one commit.
This does not implement buffered writeback, arbitrary lengths, growth,
or crash-atomic multi-file transactions.

## What changes physically

The fixed descriptor contains one canonical header, N full old pages and N
full new pages, rather than rewriting the entire nine-page bank even for
N=1. The selector names the digest of that bounded prefix. Old unused tail
pages are neither interpreted nor required to be zero. The decoder validates
the bounds before it uses the count. The header records the logical position,
page count, physical address and both image digests for every page, and the
owner, sequence, mapping epoch and transaction identity for the range.
Exchange payload layout and selector-history constraints are unchanged.

Each plan is derived from the native FILE record, DATA runlist and allocated
owners, once per range instead of per page. HOME re-derives the complete
plan, verifies all addresses before the first write, fences and reads back
every new page. Distinct pwrite calls still publish distinct decisions.
The backend is intentionally synchronous; an application does not need
to guess whether its earlier pwrite was checkpointed in the background.

## Reproduce ordinary filesystem checks

With the guest environment used by the parent fixture:

    python3 -B research/mixed-typed/test_history.py -v
    python3 -B research/mixed-typed/mixed_gate.py shared smoke
    python3 -B research/mixed-typed/mixed_gate.py split smoke
    python3 -B research/mixed-grouped/group_gate.py split
    python3 -B research/mixed-grouped/bench_gate.py

The functional gate exercises a single aligned 16 KiB operation versus four
4 KiB operations on identical starting bytes with one final fsync. A third
case visits counts 1–4, the start/end of the file, and decreasing live
descriptor lengths after bank reuse. Each case checks the full warm and
evicted target, byte-stable clean remount, a subsequent exchange, the
native allocation bitmap and unrelated disk bytes, followed by stock Linux
ntfs3 reading both logical files. Guest `/proc/diskstats` counts describe
physical *volume* of submitted writes, not elapsed time or guaranteed drive
persistence.

The separate timing gate runs identical static PID1 code on both filesystems:
sixteen 16 KiB overwrites at predetermined in-file offsets, each followed
by fsync, plus final syncfs. A whole-file warm read precedes timing on both;
the original image, file contents, kernel, guest geometry and QEMU cache
policy are shared. Alternate driver order on three fresh-guest pairs and
report each pwrite/fsync/drained time, sector count and the median paired
ratio. Do not compare these numbers with a different write size, acknowledgment
contract or guest stack. The stock driver does not implement the experimental
fixed redo protocol. Running this ordinary-operations gate does not qualify
power-loss recovery or performance on physical hardware.

## Observed, ordinary QEMU results

Both original #18 layouts passed the clean S→F→cold→S→stock ntfs3 handoff.
On the new split-layout case, one 16 KiB write submitted **92 KiB**, versus
**224 KiB** for four 4 KiB syscalls with one final fsync and the same final
bytes. Both passed whole-file verification, byte-identical clean remount,
another ownership exchange and stock ntfs3 RO. All four admitted lengths,
an exact-EOF endpoint and overlapping bank/target reuse passed separately.
This is **58.9% fewer submitted bytes**, not a 58.9% speed improvement.

On the different sixteen-transaction timing workload, the three paired
RoadNTFS/ntfs3 elapsed-time ratios (last syncfs included) were **2.90,
6.56 and 2.55**; median **2.90**. Physical writes were **1472 KiB vs 384
KiB** in all runs for 256 KiB of requested data. That gap remains material;
host noise is visible. This does not revise earlier 16 MiB one-copy results.
See [machine-readable results](ordinary-results.json) for all six unrounded
samples, exact environment, and separate pwrite/fsync time.
