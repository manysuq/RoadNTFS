# A fixed-home fsync can acknowledge before native HOME

This isolated v6 prototype changes **when** fixed-home redo returns. The
existing guarded full NEW-data record and FIX_ACTIVE selector must both be
on disk. Only then may the mounted pinned inode return success and hand the
work to a later checkpoint. There is one selected F maximum, no concurrent
S publication, and no new disk format or optimistic data-loss declaration.

* The same mount mutex serializes publication, refaults and checkpoint.
  All workspaces and the inode pin exist before ACK. Every cold buffered
  read of a selected page and every partial-write read-modify-write use the
  immutable checked NEW bytes, never the older native HOME. Warm old pages
  have been invalidated before ACK. Direct I/O, mmap and splice remain out
  of scope for this experimental profile.
* A later fixed write, S writeback, ordinary delayed worker or clean unmount
  must perform the checkpoint. It independently selects the current disk
  marker, checks the recorded actual native mapping and the complete WAL,
  drains and validates every HOME page, and records the existing terminal
  state. The next family does not treat an unflushed volatile buffer as a
  successful disk commit.
* An overlapping normal buffered write can become dirty before the native
  checkpoint; its final content must combine the acknowledged F bytes with
  the new partial user bytes. The single VFS folio-fill path implements both
  read types. Buffered S writeback drains the older F before native reuse.

## Verified ordinary Linux guest cases

In the ordinary split-layout VFS fixture the six transactions included four
F commits. For durable sequence **5, 8, 11, 17** the observed order was
ACK, read from overlay, then checked checkpoint; the last was drained on
unmount. A subsequent cold RoadNTFS access and stock Linux ntfs3 read the
exact expected complete target and reserve; the test also checks the
native bitmap, protected surrounding metadata and unrelated file bytes.

A separate actual 113-byte pwrite to offset 2000 of VCN 2999 followed an
acknowledged F overwrite of its whole 4096-byte page. A fresh folio was
needed: the guest observed an overlay hit before the S checkpoint; the
entire page (including both untouched sides) matched before S fsync, then
the full 16 MiB target matched on cold RoadNTFS and in stock ntfs3.
Final target SHA-256: 75d666ee2f55bbc237845a16a6ad379fb15e84c89a423395377b4759f0d6ce9a.

These are clean guest and read-after-write tests. They do **not** establish
device power-loss behavior, general-volume support, or faster sustained
writes. Single-slot reuse still waits for the previous native checkpoint.
The head is not for merge or deployment. Run overlay.py, partial.py and
paired.py only with the synthetic regular-file guest SDK used by #22.

### Timing: semantics yes, sustained performance **not** established

One unchanged module, fixed-session guard ON in both RoadNTFS arms,
60s delayed worker, one prepared seed cloned for each guest, three
rotated triples. 64 × 16 KiB sequential each followed by fsync: 1 MiB
per run. Timer includes final close, clean native unmount and drain.
Every result also passed complete offline target, reserve and bitmap.

| Paired total, including native drain | Trial 1 | Trial 2 | Trial 3 | Median ratio |
|---|---:|---:|---:|---:|
| Overlay / immediate HOME | 1.290 | 1.222 | 0.808 | **1.222** |
| Overlay / stock ntfs3 | 4.682 | 4.249 | 5.432 | **4.682** |

Each RoadNTFS variant wrote 4880 KiB with 450 flushes; native wrote
1536 KiB with 65. Early ACK doesn't remove any native I/O here. Across
the three runs the medians of first-call latencies were 138.5 ms overlay,
153.7 ms immediate, 140.0 ms native; those individual startup numbers
are too noisy to promote as a speedup. Median within-run p95s were
36.1, 41.4, and 8.5 ms respectively. All 576 epoch samples and raw
device counters are in paired-results.json. Paired total ratios, not a
division of independently sorted marginal timings, are the primary result.
