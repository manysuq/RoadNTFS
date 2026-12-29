# Standard DIRECT: what the Linux drivers actually do

Follow-up to #79; independent source audit and a **pure, inactive** native
FILE/guard transition prerequisite. This takes a materially different
contract than #73–79's proposed native LFS producer. No new mount option,
kernel writer, default, Strict or Witness-S change.

## Fact: replay and native journaling are different

Pinned sources are Linux stable **v7.3.8**. Both drivers' normal
metadata-writing behavior is materially different from a Windows-native
redo/undo transaction writer.

| Aspect | NTFS3 v7.3.8 | NTFS (fs/ntfs) v7.3.8 |
|---|---|---|
| Ordinary writes | `ntfs_file_write_iter` checks restrictions, calls `file_modified` and uses buffered/direct/compressed path; inode writeback updates native SI. | `ntfs_file_write_iter` calls `file_modified`, updates native dirty state and uses iomap; normal inode/MFT writeback. |
| Duplicate data | `ni_write_inode` updates SI and `ni_update_parent` propagates duplicate info into the FILE_NAME and matching parent I30 index (and can update valid size). | `__ntfs_write_inode` updates SI and has filename duplicate-state writeback; file fsync also writes parent/index/other metadata. |
| fsync | Wait for file DATA, inode, parents, dirty-clear/mirror path, sync block device, then issue flush. The flush return is not incorporated in the returned result in this exact function. | Wait file DATA and native metadata (including related parents), sync device, propagate the final flush result. Some individual metadata calls are best effort; do not infer stronger guarantees. |
| Dirty state | The native $Volume dirty bit is set during modifying paths; `ntfs_set_state` writes its native MFT record. fsync/sync can clear it, unmount tries to clear it. A sticky real-dirty state limits clearing. | The ordinary write path calls `ntfs_set_volume_flags` before data changes (its return is not checked there). Sync intentionally does not clear the dirty indicator because racing modification could lose it; quiescent RO remount/close handle clearing or recorded error state. |
| Prior journal | On mount, existing native log is parsed/replayed; RW refuses when replay is needed but not completed. After processing an initialized log, and absent the replay-needed/RO conditions, the driver fills it with FF. Ordinary SI/FILE writeback is not a native LFS append path. | Checks log structure and volume flags, handles errors/fallback to RO and hibernation, may empty the existing logfile on RW mount. It does not expose a normal native LFS append/redo/undo producer in the inspected paths. |
| Dirty input | RW dirty mount refused without explicit force; docs warn against force. | `errors=` policy affects fallback, explicit RO on hibernation/errors in the checked paths; RW remount refuses dirty/unsupported state. Do not equate every policy with unconditional refusal. |

Primary sources:
[NTFS3 docs](https://docs.kernel.org/filesystems/ntfs3.html) explicitly list
native replay and full JBD journaling as a TODO.
[NTFS3 file.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/file.c),
[frecord.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/frecord.c),
[fsntfs.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fsntfs.c),
[super.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/super.c),
[fslog.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs3/fslog.c),
and [new NTFS docs](https://docs.kernel.org/7.3/filesystems/ntfs.html),
[file.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs/file.c),
[inode.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs/inode.c),
[super.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs/super.c),
[logfile.c](https://github.com/gregkh/linux/blob/v7.3.8/fs/ntfs/logfile.c).
This is a source comparison; neither peer was executed in this stage. In
particular, calling a dirty-setting helper does not establish a checked
stable-medium fence before every subsequent mutation.

Other public peers illustrate distinct contracts, not grounds for copying:
[Slate at the pinned MIT commit](https://github.com/NullMagic2/slate-ntfs/tree/579dfebe45d0e34514d92576ad2a4da9b04a46df)
has its own native producer path as documented in #79; its precise
compatibility boundary remains unverified. [rust-fs-ntfs](https://github.com/antimatter-studios/rust-fs-ntfs)
advertises native replay/refusal and partial record production; #79 separates
the in-memory record encoding from a full native writer lifecycle.
[TTNTFS's author comparison](https://github.com/dr-kbadawi/ttntfs/blob/main/docs/COMPARISON.md)
describes explicit dirty-journal refusal/opt-in replay, not an ordinary native
Linux kernel producer. [NTFS-3G's own manual](https://github.com/tuxera/ntfs-3g/wiki/Manual)
offers a policy controlling unclean-volume mount/recovery and warns about
hibernation. These sources do not justify our discarding prior journal data
or claiming full native replay from a successful clean close.

Read-only downloaded source SHA256:
```
5c0ebe77ae1440476ceb4dc42332dc547a4805026dfd3339be9f93e42c90e3b3  fs/ntfs3/file.c
5f30fed0e2ecdaa6b3dd830bce87bf63fdaa438554f701d4335b61939916b720  fs/ntfs3/frecord.c
1467267648da857353a1feccd8f82f3a37207ba51d032b089ed7a6287f338c10  fs/ntfs3/fsntfs.c
40f579c527cab6e785de63b92c30b851a2bb33921f66ed1848cc3528d5509b96  fs/ntfs3/inode.c
157bd4845958b1bf119b355a8f244f5059e7aa619c89f38f17354f04088bfa5e  fs/ntfs3/record.c
a221f1dade47f140912e0f5b48550010ce4a2f370c6a2be8f28851a87ea47d02  fs/ntfs3/super.c
45676171f914fe06f4c1deabb2f190beddbcb88e188c9118310736afc2baee0b  fs/ntfs3/fslog.c
8d218f5c45af73cecf650aba1c19cf69c847d23778827c34ec68b6fbdcbb46b5  fs/ntfs/file.c
0a69b3cf765248659c271a9795b5539d6bdb82421b9b089626f5d4453c58d2cd  fs/ntfs/inode.c
f8218785d76927d71559caae90ee910b657825cee202deefbe9aac4adee871c3  fs/ntfs/logfile.c
0f75496f24e8e8bfc701f682ad2bda083432ac7542a669112a25e6e07aef589e  fs/ntfs/super.c
```

## Explicit proposed contract, not the native-transaction Standard

A separate opt-in **direct, unlogged, dirty-gated** variant could trade the
crash-recovery guarantee for ordinary durability, like the broad normal
Linux writer design. It would never modify a nonempty native log (no
replay or reset), never issue a private or native transaction, and must
start from fully validated already empty $LogFile and a clean, supported
volume. Strict/Witness-S remain unchanged. No automatic fallback; nobody
should mistake this mode for #73's stronger native-transaction Standard.

- Fixed allocated, initialized, aligned existing file only; protect original
  allocation, owner, size, sequence, runlists, $Bitmap, bystanders and
  control state. No allocation, extension, truncate, namespace, ACL, streams,
  root/system-file user writes or co-mounted/raw administrative writers.
- Before first DATA or SI mutation, independently resolve both exact
  primary and mirror $Volume blocks; verify the current *clean* images,
  derive both dirty candidates with forward USA, hold write exclusion,
  write both, wait every completion and check a device flush. Verify complete
  current dirty blocks. A failed operation latches the mount; no mutation
  admitted based on an intended flag or an unchecked completion.
- During the session keep both volume copies dirty. On each VFS writeback
  capture successful folio mutation timestamp under the existing locks;
  do not regress an already later committed timestamp on an older captured
  batch. Compare full live current target and guard images (no partial
  field masking) independently of a canonicalized ownership census.
  Resolve full DATA mapping and all metadata targets before any I/O. Use
  only constrained sinks that compare exact current bytes under the coherent
  cache locks and accept the exact validated candidate, not an arbitrary
  raw write function.
- Wait all DATA and native metadata completions, check flush and propagate
  error before acknowledging fsync. No metadata durability promise without
  the transport respecting its flush. An ordinary unwritten/partly written
  DATA range may remain mixed. All unclean interruptions can require an
  offline checker/repair; this is **not** a recoverable native log or an
  assurance that corruption cannot occur. Refuse RW on dirty/unsupported
  inputs or uncertain group, including disagreement of primary/mirror.
  USA only checks its update markers, not arbitrary corruption.
- Clean unmount is a *quiescent* runtime decision after drain and stable
  DATA/metadata; no outstanding writes, errors, or revalidation differences.
  Read exact current dirty guard and derive a **new** clean image from it,
  rather than writing back the old USA generation. Complete mirror+primary
  updates and checked final flush; if any error is observed, report
  unsuccessful close, do not claim clean, never clear based solely on a
  buffered candidate. Error on clearing may leave ambiguous on-disk flags;
  a subsequent independently matching clean pair is not proof of past
  flush completion. No automatic repair. An eventual production policy
  requires more than this dirty-bit indication.
- Regular-file-only synthetic QEMU with normal native readonly readback and
  clean reopen would be the qualification boundary. No power-loss or crash
  guarantee is inferred from such tests.

### Why there is no equivalent kernel module yet

The #74 registered-profile enrollment requires exact original raw native
guard and protected MFT images; its live census substitutes their pinned
canonical bytes **only after independent exact comparison**. Changing SI or
volume flags requires an additional exact independently observed postimage
authority for these separate groups, not accepting arbitrary new MFT bytes
or relaxing the comparison. #74's clean target can be re-admitted; writing
an updated SI or fresh guard USA will make those original raw checks fail.
Furthermore the previous registered strict helper restores the pinned clean
guard. Returning that obsolete encoded USA generation is not the proposed
direct native close behavior.

There is an important equivalent-effects gap relative to Linux stock:
ordinary NTFS3 mtime/ctime modification also updates native FILE_NAME
duplicates and the correct I30 parent entry, often outside the existing
admitted home groups. To match it in the bounded existing-file case, need
prove one name, exact parent identity and native index path/collation,
allocated INDX ownership/bounds, all duplicate fields and unrelated index
entries; if external INDX is required, derive the exact current INDX and
new USA shape as well. If root-resident entry, prove exact root FILE bytes.
No optional best-effort parent write should be silently omitted when
claiming equivalent effects. This is separate from LFS producer research.
Until these invariants and normal native readback are verified, enabling a
kernel mode with an unrestricted metadata sink or comparing the SI-only
path as a full stock replacement is not justified.

## Implemented prerequisite

`lib.rs` contains only standalone no_std byte-level helpers:
- For the bounded 1KiB FILE with one unnamed initialized fixed DATA stream,
  one exact SI resident value and no attribute list, validate the original
  seed and newly observed native FILE group. Permit only mtime/ctime and the
  actual USA tag to differ; all bystanders, native FILE LSN, runlist bytes,
  other two timestamps, decoded sector trailers and USA replacements remain
  byte-exact. No allocation authority is conferred: actual mapping and
  complete live owner/bitmap audit remain external prerequisites.
- For native $Volume record 3, require the entire primary/mirror group
  pair identical and match pinned seed except for the verified dirty bit
  and USA tag; reject other flags or disagreement.
- Construct a **fresh** exact next in-memory FILE or guard block using
  the current validated raw group and advancing USA (1..65534 wrap).
  Closing after a dirty transition does not restore the seed's previous
  encoded generation. A subsequent exact shape check can accept this
  later generation without masking ownership fields. No I/O is performed and
  no caller receives authority to write or clear dirty. The normalization is
  for the already validated record only; it is not a generic mutable range
  exemption.

The unit tests declare synthetic record shapes and compare all expected
bytes; they exercise all eligible USA generations. Separately,
`reference.py` reads the pinned Joakim Schicht tiny synthetic reference from
#75 in RAM, independently resolves the first MFT/mirror extents and bounds
then compares the candidate guard shapes against an independent byte
oracle. This reference has 512-byte clusters and an active nonempty native
log; it is **not** an admissible direct-mode volume. The reference checks
only the native FILE/USA encoding shape, not group ownership/durability.
Neither reference nor any image is mutated, mounted, replayed or distributed.
No new performance claim; actual kernel integration and matched QEMU are
deferred for the above authority and equivalent-effects gap.

See the cloud-only result below after compilation.

## Cloud-only results

Source 8685648; standalone Rust 1.85.1, edition 2021, -D warnings, -O.
All **6/6** tests passed in 0.19s, including all 65,534 permitted current
USA tags; each generated next image advanced the tag and preserved
collateral bytes. In-memory SI tests preserve the original FILE LSN and
all other native bytes (including runlist and birth/access time). Clean
re-admission shape accepts a later valid tag and rejects unexpected
nonselected bytes, mismatched mirror and unsupported flags. The alternate
dirty/clean candidate sequence advanced the USA tag in each transition.

The pinned public reference's actual first MFT extent (LCN 4778, length
32 clusters) covers the four FILE records; its mirror extent (LCN 16,
length 8 clusters) supplies an identical 4096-byte group. Independent
decode finds $Volume flag at record offset 442, tag 2. Candidate dirty and
clean in-memory images have tags 3 and 4 and match the independent raw-byte
oracle **8192/8192**. The input archive is hash-verified and byte-unchanged.
See [reference-results.json](reference-results.json). The reference has
active native history and is *not* an admitted mount. No QEMU run or
throughput measurement; no driver module was enabled.
