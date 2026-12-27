# Buffered range ownership (guest experiment only)

This is not a generally mountable write implementation. It modifies a temporary
copy of the real Rust parser / kernel VFS module and creates two new **regular
files** per fixture (never a host block device). It follows the existing
`../ownership-buffered` work, but uses an intentionally incompatible selector
and descriptor format. Do not mount across prototypes. The shared fixed/swap
ledger is separate work; do not enable two recovery authorities on one volume.

## What changes physically

The one admitted 16 MiB target and one hidden, preallocated equal-size
reservation provide exactly two physical candidates for every 4 KiB VCN. A
512-byte bit vector gives the target's side. The other file takes its exact
complement. The immutable capture is the existing real buffered writeback
batch, sorted by logical file position and certified against pinned folios.
Only those VCNs flip: a captured page goes into its former spare location.
There is no full-file reconstruction, copying of absent user data, allocator
change, or caller-selected physical destination. The complementary native
file is **not** a previous full-file snapshot: it keeps the previous bytes
at each touched VCN, not at every VCN of every generation.

The Rust planner reconstructs the native MFT groups from exact seed bytes,
mask and target epoch. It validates two independent allocated source extents,
complementarity/coverage, current target/reservation incarnation, sector/FILE
geometry, FILE bytes-in-use, final unnamed DATA attribute and its END marker.
It emits signed-relative LCNs, unsigned-positive interoperable run lengths,
length/padding and USA fixups, then parses its own result with the normal
driver. Unrelated names, attributes and FILE records are not rewritten.
The cold ownership census checks the immutable seed view of the two allowed
home groups and the actual volume/MFT bitmaps and all other native records.
All candidate bytes in the selected/torn HOME must match the reconstructed
generation(s); masking never relaxes bystander validation.

### Publication and ordering

1. Drain any prior ACTIVE generation, fence and audit actual native ownership.
2. Before descriptor, GUARD, DATA or any native mutation, preflight the complete
   canonical old/new maps. Reject rather than extend a FILE record or exceed
   the current driver's 32-run parser capacity.
3. Publish and fence typed descriptor, GUARD replicas and native dirty flag.
   Write only changed pages, in logical order, then fence and publish ACTIVE.
4. Only after durable ACTIVE, replace the pinned inode's logical parser, under
   the same writer lock used for read/refault. fsync need not wait for HOME.
5. The delayed worker, next reuse, or dirty shutdown drains all planned native
   MFT HOME blocks, fences, publishes CLEAN, then clears both native guards.
   No physical candidate can be reused before selected HOME has retired.
6. In cold recovery, reject impossible selector histories, reconstruct both
   native interpretations, verify selected changed DATA and replay/abort the
   single durable decision. No live-device or Windows qualification.

### Standalone proofs

`rustc --test range_codec.rs -o /tmp/range-test && /tmp/range-test`
checks overlapping reciprocal changes against a separately written decoder
and exercises alias and capacity refusals. The independent Python oracle
used by the VM comes from `../ownership-swap/partial_pairs.py`.

Source the same guest SDK env as `../ownership-swap/README.md`. Run
`python3 range_gate.py smoke` (shared MFT group, second post-ACK cut), or
`python3 range_gate.py shared` / `split` for both ACKs, worker pre-fence
and normal final drain. The two workloads dirty pages 17 and 3000, then
17 and 2999. Thus one page reverses physical side and an earlier disjoint
commit must survive. The oracle checks every byte of both 16 MiB native
files, both raw physical extents, native FILE groups, allocation bitmap,
guard restoration and unrelated bytes, with a final independent ntfs3 RO boot.
Cuts 14 and 22 give the power-loss harness explicit post-second-ACK pre-HOME
and post-first-HOME/pre-fence points. These process-stop tests are **not**
a model of volatile write cache loss; independent block-trace cases are
needed as well. A DATA-byte count is not total I/O or a speed claim.

Current limitations: one known geometry and target, lifetime pin, 32-run
parse cap, no mmap/direct I/O/namespaces or overlapping ACTIVE, no persistent
index or general allocation, no native-Windows interop guarantee, no automatic
production fallback on fragmentation. Range/file-space refusal is before
on-disk mutation and propagates buffered writeback failure. The first
prototype still spends up to nine 4 KiB descriptor pages and multiple flushes
per transaction; do not infer equality with ntfs3 from reduced DATA alone.

## Qualified checkpoint (cloud, 7.3.8-arch1-1)

Two actual buffered VFS transactions each submitted 8192 shadow DATA bytes
(two separated 4096-byte folios). They both returned fsync success and saw
the new target on eviction/refault before HOME. A frozen second ACTIVE image
had the exact native **first** MFT generation, two exact GUARD/ACTIVE selector
copies, exact descriptor, and bit-for-bit correct contents of both 16 MiB
physical twins. Reboot of a separate copy replayed generation 2; ntfs-3g
and a further independent stock Linux ntfs3 read-only guest read the exact
target and complementary reservation. All unrelated image bytes and the
allocation bitmap matched. This is a 2048-fold decrease in DATA emitted
for the tested two-page update versus #13, not a throughput or all-I/O ratio.

The split-MFT refusal suite passed: 17 scattered folios exceeding the
32-run capacity caused fsync failure and zero additional written sectors;
the complete image stayed unchanged. Invalid selected payload, mask not
matching native groups despite recomputed checksums, unreachable selector
lineage, third-owner overlap, cleared allocation bit, legacy marker and all
selector copies missing each refused to mount without modifying even one
byte. The pure Rust extent codec passed two independent decomposition /
capacity tests. Exact C selector topology matched 64 finite histories,
1680 state checks and 1361 ordered state pairs.

`range_bench.py` measures 16 completed fsyncs over 32 pwrite calls and then
final native drain under the same kernel and copied image as stock ntfs3.
`range_compact.py` is a separate, incompatible variant which persists a
single 4 KiB descriptor rather than persisting the four native MFT images
and four native guard blocks too. Its separate qualification must not be
inferred from the full-descriptor results above.
