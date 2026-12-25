# Experimental growth to three and four allocated clusters

Local isolated Rust NTFS kernel experiment after [MAPPED_RESIZE.md](MAPPED_RESIZE.md).
RO default. Explicit experimental_journal and dedicated disposable image.
Not native NTFS $LogFile, not production, not Windows interoperability.
Never recover pending custom journal with native NTFS or an older module.

## Scope

N=2→3 or N=3→4 ordinary allocated 4 KiB clusters, one new physical
cluster per operation, max 16 KiB logical/allocated size. ftruncate,
extending pwrite and actual O_APPEND, final size greater than prior
allocated capacity and at most one more cluster. Existing positive resize
within capacity uses kind20; one-cluster growth uses earlier kinds.
No arbitrary growth by multiple clusters in one operation, no multi-cluster
deallocation/truncate-zero at this stage. Unsupported/oversize requests
refuse before I/O, not partial state changes. Same conservative strict
SI/FN/unnamed DATA only, no attr list, named streams, sparse, compression,
reparse, extension, multilink, unsupported security/flags/names/geometry
or parent index layouts. 1 KiB MFT, 4 KiB cluster, bounded image/volume scan.

Prove complete old physical map in logical order and one old DATA owner;
verify native bitmap set on every old cluster. Prefer adjacent to last
physical cluster if its bit is clear, else select first clear native
bit; prove exactly zero other physical owners on new candidate, no
overlap with any old cluster, MFT/root/journal/metadata. Full active MFT
bitmap and all runlist claims (named/system included). Exclusive
owner of touched MFT and volume bitmap blocks. Old MFT/volume bitmap
overlay for recovery. Any false bit or cross-link fail closed.

Preserve prior logical initialized data, zero all formerly unused
old slack & newly allocated cluster, insert user input (which may cross
cluster boundaries), zero remaining gap/slack. Rebuild canonical
nonresident mapping pairs: coalesce physically increasing adjacent
clusters; encode relative signed LCN delta from previous *run start*
(not end) in minimal width, including negative deltas. Preserve DATA
instance; logical/initialized size new, allocated size physical
capacity; SI time, FN allocated/data size/time and duplicate parent
I30, USA. Same inode/FD and exact map refresh after durable commit,
all buffers preallocated and cache invalidated under locks, no allocation
after commit. Failure entering commit/refresh latches mount/read/write.

## Journal protocol

V3 custom kind 21, 7 or 8 distinct aligned blocks depending on N:
[dirty, N old data clusters logical order, new data cluster, volume
bitmap, target MFT block, parent MFT block]. Header parent number/
sequence and new logical size, input offset/length. Complete old/new
images. Maximum workspace 2×8×4096 = 64 KiB, no slot count cap increases.
Old and new data plus original free bytes logged and checksummed.

Forward:
1. old/new log and flush, PREPARED and flush;
2. dirty flag and flush;
3. all initialized data blocks and flush;
4. native new bitmap bit set and flush;
5. target mapping & parent update and flush;
6. COMMITTED flush, prior dirty restore flush, CLEAN flush.

Undo: restore target+parent before flush, then clear new bit and flush,
then restore *all* old data blocks and prior free-cluster bytes and flush,
then dirty/CLEAN. No new cluster visible before data and bitmap reservation
durable; never clear reservation while new mapping exists. Repeated
rollback valid until CLEAN. COMMITTED requires exact new mapped blocks
before clean. Before replay validate all log CRCs, old/current/new byte
mixtures, independent physical plan and OLD multi-run owner proof,
deterministically reconstruct exact new images including signed mapping
and user input. CRC integrity is not hostile-media authentication.
No native mounts during dirty intermediates.

## Verification

Run unprivileged from isolated checkout:
```
RNTFS_CPUSET=8-9 python3 -u scripts/many-test.py
rustc --test --edition=2021 -C overflow-checks=yes parser.rs -o tmp/many-native-tests
tmp/many-native-tests --test-threads=2
```
Actual Arch 7.3.8, QEMU, private 64MiB independently seeded image.
- 2→3→4 adjacent to last physical mapping: ftruncate and pwrite, then
  retained positive resize to 16384; exact logical/physical contents.
- 2→3 noncontiguous forward allocation with neighboring blocker.
- 3→4 backwards O_APPEND after freeing lower LCN and occupying next
  neighbor. Final actual mapping LCNs [292,294,296,293] with four signed
  mapping pairs, all logical and physical data, stale bytes/gaps/slack,
  exact one new native allocation bit per transition, native statfs.
Old FD sees same inode/new map and st_blocks 24 or 32; larger/unsupported
requests refuse. Rust reopen and stock ntfs3 RO remount, independent
ntfscat, ntfsfix -n and raw MFT/FN/I30/bitmap checks.

47/47 Rust model/parser tests including canonical signed delta from
previous run start with coalescing, all before/after/torn write/flush
cuts for 7 and 8 block transactions, repeated undo. Actual QEMU fault
suite 11 forward write-stage errors and 12 backward errors (all write
stages including PREPARED and CLEAN), interrupted rollback in both
paths, exact normalized whole-volume rollback/finalization and native
remount. 17 corrupt owner/bitmap/MFT or log refusals SHA-identical,
including CRC-rebuilt dishonest new slack or signed mapping in both
paths, old/new owner aliases during pending replay. These are deterministic
VM tests, not actual power-loss proof or Windows chkdsk conformance.
[results/many-suite-checks.txt](results/many-suite-checks.txt),
[results/many-model-tests.txt](results/many-model-tests.txt).
