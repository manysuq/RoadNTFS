# Native LFS reference evidence (read-only)

After #73 native SI design and #74 validation work: inspect a genuine public synthetic NTFS sample from an independent author. The exact MIT-licensed [Joakim Schicht LogFileParser sample](https://github.com/jschicht/LogFileParser/blob/30827368f305b3b7f98417ad06fb1e299e6aef7e/SampleTinyNtfsVolume.zip) contains a tiny NTFS partition and its actual native 2 MiB log. Independently parse with [dfir_ntfs](https://github.com/msuhanov/dfir_ntfs/tree/ec3ae0884048ade106c91a68dab7c9fb3af393bf) and a bounded local structural reader. This is static analysis of already-published synthetic bytes, not a cut, operation on a real device, replay, or journal creation. Do not copy the archive into this repository; pin its digest; publish only numerical structure/shape and reproducible code.

Initial observation: both native RSTR USA pass, version 1.1, active NTFS client, exactly 45 sequence bits at the 2,097,152-byte log size (the #73 validator width, not the Linux fallback initializer's 46). The latest restart LSN and its predecessor reference valid records **in the native tail copies** even though the destination record page is not present in the circular area. The tail copy is thus substantive, not optional padding. The reference volume uses 512-byte clusters rather than our 4 KiB profile, so wire archaeology does not qualify our writer.

Other primary sources: [TT NTFS's journal notes](https://github.com/dr-kbadawi/ttntfs/blob/6bb4ef2c8443ea59f7dd01b2c30253a6d51476b7/docs/LOGFILE.md) report real native Windows restart/capture and clean close comparisons, but expose a replay/mark-clean facility, not a native append writer; the raw captures are not in its public tree. [Impossible OS NTFS notes](https://github.com/rizonesoft/impossible-os/blob/main/docs/storage/ntfs.md) explicitly describe dormant, unarmed journal code and missing replay integration, not a verified writer. No proprietary source or binaries are used.



## Reproduce the pinned reference

In a disposable research checkout, obtain the two upstream files from the
exact revisions linked above. This audit accepts only the digest-pinned
regular files; it reads two archive members into RAM, does not extract or
mount a volume, and executes the separately pinned public parser source
without recovery enabled. Its JSON contains numeric geometry and structural
observations only, not filenames, timestamps, or file contents. The GPLv3
external parser is not vendored, linked into RoadNTFS, or redistributed here.

    python3 research/standard-native-reference/reference_audit.py \
      --archive /path/to/SampleTinyNtfsVolume.zip \
      --dfir /path/to/dfir_ntfs/LogFile.py

The source hashes, full structured observation and repeatable command are in
[results.json](results.json). Two runs in the cloud completed successfully.
The native nonresident MFT mapping independently resolves FILE 2's DATA;
every byte of that native $LogFile equals the separately included log.
No input bytes changed.

## What is actually resolved

| Structure | Latest reference | Previous reference |
|---|---:|---:|
| Restart page | 0 | 1 |
| Current/client restart LSN | 1,073,073 | 1,072,982 |
| Client oldest LSN | 1,072,982 | 1,069,905 |
| NTFS checkpoint start LSN | 1,072,982 | 1,072,494 |
| Open attributes | 344 B, 7/8 allocated | same |
| Attribute names dump | 46 B | 46 B |
| Dirty page table | absent | 3,096 B, 4/32 allocated |
| Transaction table | absent | absent |

- Both restart and all 45 native RCRD pages pass exact sector-USA decoding
  and independent parser comparison. The other 465 pages are all FF.
  Both tail headers target byte 192,512 (logical page 47), which is all FF.
  Physical page 2 holds the latest restart record at in-page offset 3464;
  both tail snapshots contain the previous record at offset 2736.
  The previous checkpoint's dirty-page dump begins on physical page 46 and
  continues in the payload area of tail page 2, rather than a populated
  logical page 47. Native tail pages are part of reachable log history.
  The bounded lookup describes **this pinned sample**, not a general
  wrap/restart/tail selection algorithm.
- NTFS client restart payload v1.0 is 112 B. The table dumps' redo operations
  29/30/31, lengths, exact references and restart table free chains agree
  across the wire checks and the independent decoder. Open-attribute slot
  byte offset 24 is genuinely unnamed MFT DATA, FILE reference 0:1.
  The dirty page table has entries 96 B = 32 + 8×8 here.
  The newest checkpoint has no dirty-page or transaction table. The
  separate volume information flags are zero despite an active LFS client.
  Therefore the volume dirty bit alone does not establish log lifecycle state.
- The independent raw historical scan (recovery disabled) returns 791 NTFS
  records, 779 actions. Ten ordinary-file timestamp-only examples use
  UpdateResidentValue (7/7), equal 64-byte redo and undo covering bytes from
  SI + 8 to the end of its resident value (72 B). Differences are confined
  to the initial 16 bytes, mtime/ctime. Exact FILE locations are resolved
  using the sample's actual MFT runlist: two 512-byte LCNs per 1024-byte FILE
  record, correct target VCN/offset, SI attr at record offset 56, resident
  value offset 24, action attribute offset 32. Each is immediately followed
  by a linked same-transaction ForgetTransaction (27) with undo operation
  CompensationLogRecord (1) and undo-next LSN 0. No explicit CommitTransaction
  (26) appeared in the 779 *raw-visible* actions; there were 104 Forget
  actions. These are structural observations, not proof of persistence
  ordering, transaction acknowledgement, or absence of Commit in other media.

## Sequence bits: use native validator semantics

The pinned [Linux fslog.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c)
restart-area validator and [NTFS-3G logfile.c](https://github.com/tuxera/ntfs-3g/blob/02314e9497e4144da4b6625046f04d37e8f9f8ee/libntfs-3g/logfile.c)
compute 67 minus bit_length(log_size_bytes), so a 2 MiB log has **45**
sequence bits and 19 low offset bits (offset in units of 8 bytes). Both
native reference pages independently confirm 45; their LSNs and actual
physical/logical locations round-trip. For a 2 MiB power-of-two size,
Linux's log_create fallback derives file_data_bits from
blksize_bits(size) - 3, giving 18 and hence 46 sequence bits.
log_create_ra copies that value into its fallback restart_area object.
This is a source-level discrepancy, not an observed upstream on-disk
failure; the fallback is part of mount/replay/clean-reset code and is not
a verified native active log producer. Do not copy its width or infer a
native format from Linux's in-memory fallback. For the bounded producer,
start with the native width and independently validate offset and
sequence number arithmetic before supporting wrap.

## Revised native SI design and engineering gates

The previous #73 equal-length 16-byte SI design is accepted by the
observed Linux reader's bounds, but the native regular-file examples here
write the entire value suffix. For our **different** 48-byte SI fixture, a
candidate should use a 40-byte equal-length suffix at offset 32 (preserve
every other byte exactly). The raw sample also has 40-byte updates to
FILE 5's 48-byte SI; those include changes beyond the timestamp pair and
are not clean ordinary-file equivalents. For 4 KiB clusters, ordinary
FILE64 (1,024 B) lands in VCN16, LCN20 in #73's fixture with block offset 0,
and one target LCN rather than copying the sample's two-LCN encoding.
A 4 KiB LFS page would geometrically have one 4 KiB cluster per dirty-page
entry, not the sample's eight; this requires independent native evidence.
No new metadata operation or encoder is activated on the mount path.

The missing work is a real native LFS **producer** and lifecycle, not an
extra write of an invented restart header:

1. Acquire openly licensed, independently generated native synthetic
   references of the exact 4 KiB-cluster / 1 KiB-FILE profile: initialized
   empty/closed log, ordinary open/checkpoint, one timestamp transaction
   and clean close. Include one clean journal-reservation/wrap witness.
   These are ordinary producer states; no fault or replay experiments
   are needed for acquisition. Validate independent decoder agreement
   using exact wire lengths, client IDs, RSTR and tail/normal-page geometry,
   and filesystem mapping. This existing sample is not a trace of when
   durable writes occurred and cannot provide that ordering.
2. Specify bootstrap and lifecycle separately: exact initial RSTR/client
   epoch, initial checkpoint references, durable publication order including
   volume primary/mirror state and dual RSTR, legitimate tail alternation
   and promotion, safe sequence reuse and capacity reservation, logical
   checkpoint oldest-LSN retention while home metadata remains dirty,
   and close only after every required native home write is durable.
   Derive these transitions from a verified producer or authoritative
   specification, not from a guessed interpretation of a final snapshot.
   A fallback mark-clean facility cannot supply this contract.
3. Implement a bounded independent wire codec with exact USA, restart-table,
   client-chain, record/page payload and tail arithmetic; test decoding
   against native reference bytes and compare generated ordinary states
   with an independent reader. Then integrate a real append/checkpoint
   state machine with checked I/O, explicit native operation/transaction
   semantics, home FILE LSN and USA handling, and fail-closed support
   checks. Do not skip metadata journaling because DATA old-or-new is
   relaxed. A clean native shutdown must not simply overwrite or erase
   a still-required log.
4. Only after these prerequisites, build the opt-in Standard prototype
   over the same registered fixed-extent file scope and run ordinary clean
   QEMU, native exact DATA/SI verification and full accounted metadata
   effects, with matched stock timing. Clean tests establish interoperability
   observations, not general Windows compatibility or crash qualification.

No verified independent native append producer was found in the cited
open implementations. Linux ntfs3 and NTFS-3G implement important
recovery/reset pieces; TT NTFS exposes a clean-marker/replay path;
Impossible OS explicitly leaves its journal producer unarmed. No new
kernel $LogFile writer is justified by the evidence yet. Stop at this
engineering gate rather than misrepresent a fabricated journal as real
Standard. The #74 bounded frozen-timestamp data-only path remains as
documented and is not full Standard. No performance number changes in
this research draft.
