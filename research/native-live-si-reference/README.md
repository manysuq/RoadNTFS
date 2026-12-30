# Native live SI terminal-before-home: bounded USB reference

This is **a real native Windows NTFS producer observation and independently
qualified, finite restart-reachability proof**, not a driver change or a claim
of arbitrary Windows-compatible recovery.

The missing witness from the earlier terminal audit is now available for this
particular synthetic 4 KiB cluster / 1 KiB FILE / LFS 1.1 profile. A native
UpdateResidentValue for a single target FILE and its directly linked
ForgetTransaction are in a completed virtual-device FUA tail copy while the
home FILE still has its exact OLD bytes. Both actual restart roots can reach
that transaction under the recorded tail topology and the independently
checked reader contract. This is not an explicit native CommitTransaction
record, a general disk atomicity guarantee, or a power-cut/restart replay test.

## Provenance and limits

A fresh isolated Windows 11 release 26H2 build 10.0.26300.9457 was installed from
a supplied ISO whose SHA-256 matched Microsoft's official Russian x64 table
(`3dd71e8f84bfdc0054e1c4383db2eac921d21952ac03b2231cb6e9610a2f7423`;
[official download](https://www.microsoft.com/en-us/software-download/windows11)).
Only a generated 1 GiB zero-filled secondary virtual device was observed.
No Windows OS image, installation media, personal files or real disk is part
of the fixture. The guest was shut down normally. The complete generated
scratch capture is retained privately; the public fixture contains only
needed byte ranges and seven actual selected write requests.

QEMU 11.1.4/KVM, local Unix NBD, one serialized client, actual backend
`fdatasync` before successful FLUSH/FUA replies, no injected delay or fault.
The guest saw a **fixed NTFS volume on USB**, 512 logical/512 reported physical
bytes per sector, NTFS 3.1, 4096 cluster, 1024 FILE, active LFS 1.1. Although the
QEMU USB device was configured with 4096 physical-sector and write-cache
properties, Windows reported 512 physical and its actual device policy was
Quick removal (write caching disabled). That policy was not changed. Hence
this result is **not SATA-equivalent**, not a test of physical SSD power-loss
persistence, and not a throughput estimate.

Native Win32 query confirmed MFT LCN 85845, mirror LCN 2, MFT length 262144.
The generated FILE38 has one link, nonresident regular 16 MiB DATA; its
deterministic contents were independently hashed in the complete captured
prefix before and after the operation. The original guest probe verified
before/after size, allocation, attributes, links and File ID. It performed
one SetFileInformationByHandle(FileBasicInfo), LastWriteTime and ChangeTime
advanced 120 seconds, other requested fields unchanged, no content writes or
explicit FlushFileBuffers within this passive arm. It then waited 90 seconds,
closed, and waited 30 seconds. Other native bookkeeping actions appear in
surrounding transaction instances; we prove the specific SI-only target
transaction, not that the whole API call generated no other metadata traffic.

The independently verified private full synthetic trace had 807 requests
(471 FUA writes, 332 reads, 3 FLUSH, 1 disconnect), 806 QEMU matching replies,
29,078,016 payload bytes, all 474 actual durability boundaries committed via
domain-separated 4 KiB Merkle roots, and exact final flat SHA
`9f5ad5255633b7d8d24452d7fff674fd8ae3a1df50202922f1d3aa97e7a21af6`.
The private replay started from a deterministic 1 GiB all-zero image, checked
every event-chain digest, actual payload, read digest and matching QEMU
request/reply tuple. The selected full-prefix SHA values were independently
recomputed, including seq794–801 and 805. See private-verified-summary.json:
this is an explicitly scoped verified summary, not the public full trace.

## Actual selected observed sequence

All seven listed selected writes were FUA writes with successful backend
`fdatasync` and independently observed QEMU success replies. Each step is
not inferred from a static record ordering.

| Request seq | Actual physical effect | Target FILE |
|---:|---|---|
| 794 | Earlier stable baseline | exact OLD, LSN 0x20317e |
| 795 | tail copy 3 (logical circular page 26) | exact OLD; SI 0x20357a + Forget 0x203595 present |
| 796 | other metadata page | exact OLD |
| 797 | other MFT page | exact OLD |
| 798 | target 4 KiB MFT page | exact NEW, LSN 0x20357a |
| 799 | circular page 26 | NEW |
| 800 | next tail copy | NEW |
| 801 | newer RSTR | NEW |

On the actual completed seq795 prefix, both RSTR pages are valid, root 0
(current 0x20352d) is newest, root 1 is 0x203477. Both tails address logical
page 26, former copy 2 ends at 0x20352d, newer copy 3 ends at 0x2035b9.
The ring destination and next page were both all-FF. The tail has the
expected sequence number and valid single-page/end geometry. This is the
bounded topology qualified against the pinned raw reader and the
[ntfs3 tail scan and selection](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L1920-L1968),
[tail current LSN promotion](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L2077-L2083),
and [restart root selection](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L3968-L3998).
An independent DFIR parser applied the candidate tail on an in-memory copy
only; every qualified raw header and client body was compared against it.

- Root 0 interval 4→11 and root 1 interval 35→42 actual records, walking
  exact aligned LSNs; each previously reachable header/body retained.
  Both old/new checkpoint and OAT/names/DPT dependencies are verified, with
  the complete allocated/free table bounds. Root 0 has no initial DPT or
  transaction table; root 1 has a real matching dirty-page entry
  slot24, VCN9, LCN85854, transfer 4096, oldest 0x20304d, no transaction table.
- Both OATs resolve slot 24 to the native unnamed $MFT:$DATA. The source-level
  [analysis dirty page handling](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L4633-L4706)
  allocates matching page metadata for the op7 in root 0's case; root 1
  already has the specific page and older floor. Both actual root analyses
  can reach the SI after their checkpoint start. Source
  [Forget frees the slot](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c#L4832-L4848).
  The target instance is Prev=0, UndoNext=0, transaction slot24,
  op7/undo7 LSN 0x20357a directly followed by a Forget op27/undo1 with
  Prev=0x20357a and no payload. This is distinct from other transactions
  reusing slot24.
- Update targets VCN9/LCN85854, cluster block offset4 (512-byte units),
  attribute-record offset56, attribute data offset33: FILE38 raw offset89,
  63-byte redo/undo. The undo bytes exactly match OLD, redo bytes exactly NEW.
  Patch, set the exact published home LSN and next native USA value, then
  protect both FILE sectors: the entire 1024-byte NEW protected FILE
  matches byte-for-byte, and the normalized inverse is exact. Old/new
  SHA and target data run/hash in results.json.
- The other FILE records in the affected 4 KiB MFT page cannot be called
  raw-identical: FILE36 and 37 advance USA 4→5 without any logical
  change. Their complete re-protection is exactly reproduced; FILE39 is
  raw-identical. In the public slice all seven physical writes are verified
  outside the actual probe DATA extents.

No runtime recovery feature follows merely from this witness. It closes the
specific missing target-profile producer-ordering/restart-reachability gap
for this observed USB case, not practical universal recovery. Next steps are
a read-only bounded native restart model over this exact fixture, independent
synthetic fault cutpoints (including root validity and torn FILE/page
handling), and eventually separate native replay on an authorized generated
clone. Do not equate modeled admission with native Windows replay or claim
performance from this capture.

## Reproduce the slice proof

Python 3 standard library only, plus the same two separately pinned open
source inputs previously used by the native terminal audit:

- [DFIR LogFile.py at ec3ae08](https://github.com/msuhanov/dfir_ntfs/blob/ec3ae0884048ade106c91a68dab7c9fb3af393bf/dfir_ntfs/LogFile.py),
  SHA `e3bb9d488c5fed46c28fc44c486a45df100808b0d09cce9d3ab78b9bdf347b5e`.
- [Linux ntfs3 fslog.c v7.3.8](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c),
  SHA `45676171f914fe06f4c1deabb2f190beddbcb88e188c9118310736afc2baee0b`.

Run from this directory:

```sh
python3 oracle.py --dfir /path/to/LogFile.py --linux /path/to/fslog.c --selftest > fresh.json
cmp fresh.json results.json
```

The pinned, lossless compressed synthetic slice is 35,865 bytes. It stores
actual base boot/MFT/journal and complete affected byte ranges, each selected
payload and event chain, matching QEMU records, and exact observed hashes.
There is no fabricated byte range: the oracle rejects lookup outside supplied
actual ranges. Four negatives (payload corruption, event-chain corruption,
tail USA corruption, exact home postimage corruption) must fail closed.

The synthetic deterministic DATA hash in the public oracle is the expected
content with independent private trace confirmation; the public slice does
not contain the 16 MiB DATA stream. It separately proves that these writes
cannot intersect its exact unchanged allocation.

No mount, kernel code, runtime paths, or physical storage experiments.

### Optional producer / full-trace audit sources

The capture commands used the original generated guest Win32 probe
(guest_si_probe.c) and the bounded single-client local NBD backend
(nbd_capture.py). The original capture's ISO contained the compiled x64
probe, not a third-party executable. The source is included without binary.
MinGW build: `x86_64-w64-mingw32-gcc -O2 -std=c17 -Wall -Wextra -Werror -municode -static guest_si_probe.c -o si_probe.exe`.
The original init invocation's strict open-handle information check refused
after the successful flush; the process closed, and the actual native raw
durable baseline was independently validated before any SI change. The
subsequent unchanged strict passive probe passed both before and after.

verify_full_capture.py implements the complete independent cloud replay
against the **separately retained, authorized private synthetic trace**.
It does not fetch files, mount anything, or assert that the full raw trace
is included in this repository. It requires the caller's own unpacked private
generated-capture directory; it creates a fresh sparse reconstruction there
and rejects an existing output. The public oracle above is the bounded
self-contained slice proof and is the normal reproduction entry point.
