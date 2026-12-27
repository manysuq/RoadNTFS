# A fixed-home checkpoint and next DATA WAL can share an ordering barrier

Scope: one already-allocated, ordinary 16 MiB DATA stream, bounded
overwrites covering 1–4 pages (including unaligned writes), frozen native extent ownership, 4096-byte pages.
This is a new, isolated F-only **research format RNP2FX01**, not an option
to stack over v6 or compact S. Neither the volume nor the private range
comes from user-supplied sectors. Each guest fixture independently checks
native FILEs, runlists, the reserve, the volume bitmap and control-file
identity before permitting writes. The initial prototype only accepts its
pristine registered native mapping, not arbitrary NTFS files.

At most one acknowledged F can still be absent from native HOME. Its
immutable afterimage serves normal reads. The previous #27 experiment
drained that decision to a separately durable terminal **before** admitting
the next operation. It therefore delayed, but did not eliminate, any of the
450 measured flushes. Here the previous decision remains selected all the
way through the next attempt's preparation:

1. Under the existing inode, invalidate and mount locks, verify the current
   selected record and actual native map. For each page of the incoming
   write, take OLD from the previous acknowledged record if it overlaps,
   from native otherwise. Record complete OLD and NEW before modifying
   anything; never construct an overlapping OLD from stale raw HOME.
2. Write the **previous** selection's NEW to native HOME and the incoming
   self-contained descriptor/OLD/NEW to the **other** payload bank. There
   is no write to the incoming HOME in this phase. Issue **one shared
   barrier**. Read back the old native HOME and the incoming staged body.
   The older selected body is not overwritten.
3. Publish the new descriptor identity in the alternate marker bank,
   issue the second barrier, check both disk copies, and make the matching
   immutable buffer visible before returning userspace success. The
   previous logical bytes are already native; its overlay can be discarded.
4. Before handing the volume to stock NTFS, apply and verify the last
   outstanding HOME, publish CLOSED, and clear the native dirty guard
   under the usual checked flushes. The initial OPEN marker and native
   dirty guard are not skipped, nor is the final drain excluded from
   measurement.

Unlike a bounded cumulative WAL, the active payload doesn't grow across
fsyncs; a long disjoint stream doesn't force a union-sized arena. This version
does retain full old+new bytes and writes native HOME once per transaction.
Host-device latency, native Windows journal integration, arbitrary namespace,
mixed F/S ownership and power-loss qualification are **not established**.
Replica disagreements deliberately refuse rather than guessing. The new
profile should not be used on user disks. Normal checks are reported
separately; the safety comparison with other profiles cannot be inferred
from warm timings.

For eventual integration, S may not adjust any ownership used by a pending
F. An explicit selected clean native checkpoint plus a shared owner/checksum
generation is required, not mounting two independent journals opportunistically.

## Ordinary observations

* On an actual 7.3.8 kernel, seven 4..16 KiB aligned writes with repeated
  VCNs, the terminal page and two separately closed sessions passed full
  retained-reader and cold stock ntfs3 checks. The final target SHA-256 was
  `8002ce05354140becdb7a188d896cdeef3bbef5354de4ffb8ed9c16080096d72`.
* A separate run covered short unaligned 113/7/11/1/1/8191/121-byte writes,
  page-boundary and terminal-byte updates. After each acknowledgment the
  whole 16 MiB target was compared through an independently opened
  retained reader. After each close an independent encoder reproduced all
  88 KiB of both marker banks and the two WAL bodies (including latest
  logical OLD on overlaps and every unused tail byte). Both native files,
  allocation bitmap, untouched disk sectors, a further cold no-edit mount
  and stock ntfs3 RO matched. Target SHA-256:
  `4dfcfa19ba78c541fa51172cc98db38e9f94258dbef5b4ae339061af3d58805d`.

These are ordinary tests, not evidence about interrupted persistence. The
separate scheduler-qualified benchmark includes the final native handoff.

## 64 × 16 KiB, one fsync per pwrite: fewer writes, not a proven wall-clock win

Three rotated triples, 1 MiB per guest run, same user binary and address
sequence, two Road formats (v6 held-guard inline vs P2), stock ntfs3,
private regular images, native clean unmount included. Every full native
target/reserve/bitmap independently checked after each measured run. All
576 userspace request latencies and device stats are in
[matched-64x16k.json](matched-64x16k.json).

| Total including native handoff | Inline v6 | Pipeline P2 | ntfs3 |
|---|---:|---:|---:|
| Guest physical write, KiB | 4880 | 3872 | 1536 |
| Guest physical read, KiB | 1024 | 1024 | 0 |
| Guest device flushes | 450 | **133** | 65 |
| Marginal median elapsed, ms | 3559 | 1978 | 1051 |

P2 performed 317 fewer flushes and wrote 1008 KiB less than inline;
counts agreed across all three trials. Same-trial complete elapsed
P2/inline **1.007, 0.260, 1.148** (median 1.007, i.e. *no demonstrated
elapsed improvement*). P2/native **2.732, 1.142, 3.582** (median 2.73×
longer). Ratios of the separate median columns are not a paired result.
This narrows the next target: re-observe actual maps but avoid redundant
full-owner scans inside the same locked call. No unqualified speed or
recovery parity, and guest I/O is not physical hardware throughput.
