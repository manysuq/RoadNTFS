# Experimental resize of an already allocated one-cluster NTFS file

Historical stage document: follow [FREE_ONE.md](FREE_ONE.md) for later supported operations.

Local branch following the verified class-7 allocation prototype
([ALLOCATION.md](ALLOCATION.md)); NOT production or native $LogFile support.
RO default; requires explicit experimental_journal and the dedicated
regular disposable test image. Do not mount/recover pending custom log with
native NTFS or an older module.

## Scope

Positive ftruncate sizes 1..4096, extending pwrite, actual O_APPEND with
EOF calculated under the inode+mount writer locks. File must already have
one allocated, plain, contiguous 4 KiB cluster and positive initialized
length. Same conservative SI/FN/unnamed DATA only, one link, plain flags,
ASCII FN, resident leaf parent, 4 KiB cluster/1 KiB FILE geometry. Allocation
bit stays set and the single physical mapping remains identical. No
nonresident deallocation or multi-cluster growth in this stage. Existing
ordinary same-size overwrite continues through the prior data journal.
Zero-size truncate of such files refused. Large/unsupported requests fail
before I/O.

Read original entire mapped data block; retain logical data, zero old
slack and any new gap, write input if extending, zero all bytes after new
EOF (including previously initialized truncated tail). Update DATA real and
initialized lengths, SI times, FN allocated/logical size and times, duplicate
parent I30 key. Preserve mapping pairs, attr instance, physical allocated
length, other records. All checks, ownership scan, output blocks, scratch,
resident scratch allocated before any mutation. Invalidate file page cache
under locks; refresh committed mapping with no allocation afterward.
Failure after entering commit latches mount and file cache access. Existing
inode/FD observes new length and physical sector count (8); no page writeback,
shared-mmap, splice or direct-write support.

## Custom journal

Version 3 kind 12, 4 aligned physical blocks in plan order
[dirty, existing data, target MFT, parent MFT]. Header carries parent record/
sequence, new size, write offset and length. Full old/new log and CRC, PREPARED
flush, dirty flush, data flush, target+parent flush, COMMITTED flush, prior
dirty restore+flush, CLEAN+flush. Undo first restores target/parent and
flushes, then data and flushes, dirty and CLEAN; repeatedly safe while
PREPARED remains. For shrink, the intermediate dirty state may contain a
zeroed tail with the old size; native mount must not be used before recovery.
COMMITTED checks exact new block contents except dirty, which is restored.

Recovery reconstructs the exact new blocks from checksum-verified old
images, unchanged physical plan, logged user payload and timestamp; requires
current blocks to be entirely old/new mixtures (COMMITTED exact new except
dirty), verifies old-overlay ownership against full MFT slots and bitmap,
native volume bit set, one target plain DATA owner and exclusive bitmap
owner. Refuses malformed/ambiguous layouts, including attribute lists and
extension records. CRC is not hostile-media authentication. The old
allocation proof is shared and the volume bitmap cannot change in this kind.

## Verification method

Run with dedicated checkout as unprivileged user on Arch test host:
```
RNTFS_CPUSET=8-9 python3 -u scripts/grow-test.py
rustc --test --edition=2021 -C overflow-checks=yes parser.rs -o tmp/grow-native-tests
tmp/grow-native-tests --test-threads=2
```
Harness creates fresh 64 MiB image with stock ntfs3 then applies class-7
promotion, runs class-12 shrink/grow, concurrent independent O_APPEND
descriptors, writes gap and full-cluster boundary, old open FD verification,
Rust reopen and native RO remount, independent ntfscat/ntfsfix -n and
raw data, LCN and entire bitmap check. QEMU blkdebug failure injection,
abrupt guest kill, exact normalized whole-volume old/new oracle, independent
raw FILE/FN/I30/dirty check (journal area excluded), native RO reopen.
Fault and corruption tests reject dishonest checksum-valid log and invalid
cluster ownership. Host model simulates writes, flushes, torn writes and
repeated rollback interruptions. This tests deterministic guest failures,
not actual hardware power loss or Windows chkdsk compatibility.

Verified on fresh independently prepared image: 33/33 Rust model/parser
tests pass. 10 actual transaction error stages (including shrink commit
and shrink dirty-clear), one interrupted rollback, exact whole-volume
rollback/finalization, native remount; three malformed owner/log refusals
byte-identical. Full guest suite and model summaries:
[results/grow-suite-checks.txt](results/grow-suite-checks.txt),
[results/grow-model-tests.txt](results/grow-model-tests.txt).
