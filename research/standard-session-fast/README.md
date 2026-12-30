# Separate conditional NORMAL session experiment

**Stage-only, synthetic Standard fixed allocated DATA.** The current default,
main branch, previous Standard full-census path, shadow stage, E2, Witness and
strict/mediated contracts remain separate. This does not authorize an arbitrary
NTFS volume, metadata operation, allocation, timestamp update, journal replay,
real device, external writer, or recovery claim. The existing enrolled
synthetic 128 MiB / virtio-blk geometry + fixed file requirements remain.

## Trust contract and local authority

The explicit experimental module parameter `standard_normal_contract_fast=1`
**and** the separate mount flag
`standard_normal_contract_fast_no_raw_metadata_writers` are both required on
top of the unchanged Standard lab admission. Fast and shadow are mutually
exclusive; unlike normal/fast, strict terminal mode is still refused.
Reconfiguration and a different mode on an active shared superblock are
refused. These checks do **not** prevent a privileged external raw writer, a
stacked/aliased bdev writer, modification through the backing file, firmware
mutation, or use from another OS. The ordinary mounted-filesystem assumption
is that none performs a raw or metadata write while this mounted owner lives.
Strict mediated authority would require independent enforcement; this mode
does not satisfy it.

1. Mount retains exact full home/native derivation/clean/empty-log/control
   binding/native census. The first warm batch retains the original full
   live census and independent native and Rust per-member resolution.
2. Before first submission, derive *every* target page through the C native
   origin and length-checked independent Rust CachedFile FFI, require exact
   equality and unique bounded physical pages. The immutable map and its
   mount/owner/sequence, bdev/geometry, exact parser-census allocation
   identities/lengths, zero epochs/layout, map generation and unique gate
   incarnation are tied to the same writer mutex and pinned inode.
3. No omission before successful ordinary completions **and** checked
   flush/publication. No reuse when pending, dead, stale, wrong owner,
   changed epoch, changed map/geometry/state or latched failure.
4. Only later repeated whole native-origin census can be omitted. Exact
   boot, target and reserved FILE home, volume guards and all 38 control
   pages are still re-observed, plus checked independent C/Rust physical
   resolution and immutable-map agreement for *every batch member*.
   No shortcut around the sink's bounded/current/nonoverlapping plan, cache
   refs, coherent locked buffers, actual all BIO completions or checked flush.
5. The old layout mutators refuse under fast; the existing Standard writer
   has no metadata/allocation/journal authority. Parser-level observed
   integrity errors are atomically latched while still serialized, before
   releasing the write mutex; actual bulk-read negatives latch as well.
   Check the latch at admission, pre-submit and after the checked fence with
   an atomic RMW. Any error/revocation prevents future reuse; all actual
   in-flight completions drain before releasing batch ownership. Reopen
   creates a new session and repeats complete mount admission, not a stored
   certificate. An accepted pwrite is not a durable fsync acknowledgment.

## Bounds and verification

`stage.py` projects the exact already-tested shadow source manifest into a
new candidate directory; the fallback path remains and the production source
is untouched. `fast_ffi.rs` validates exact C allocation lengths, alignment,
output aliasing, run count/capacity and checked per-run arithmetic before
forming a run slice. Live Rust-initialized header provenance is required,
not arbitrary bytes interpreted as Rust values.

`source_audit.py` independently reverses the intended Standard/sink
augmentation to exact old source, checks immutable map, admission,
completion/fence/ack order and source lifecycle markers. This is a source
projection/access-path audit, not a machine-checked proof of all Linux VFS,
DMA, storage failure, kernel memory/stack or media behavior. Host C uses the
actual adapter with mock lower I/O/oracle while Rust tests call the actual
new FFI on bounded fixtures. They are not block-device tests.

All QEMU tests accept only fresh enclosed regular-file clones using the
signed pinned lab. `admission_guest.py` checks refusal and no-data-write
activation with identical whole images; `fault_fast.py` checks real ordinary
completion/fence errors before and after qualification and an observed read
error afterwards; `mutator_guest.py` additionally runs real VFS metadata/resize/
allocation/mmap/unaligned-write refusals between two qualified DATA
publications with whole-image verification; `compare_fast.py` uses identical independent native
prepared clones, four counterbalanced arms and actual grouped fsync with
full raw Road image equality, native ntfsprogs + stock read-only verification
and fresh Road reopens. Stock NTFS3 may change timestamps/native metadata:
timing is contextual, not a claim of equivalent journal or crash semantics.
Only these synthetic fixed DATA workloads are measured, not sequential
throughput of arbitrary files. No power-cut recovery or real-device safety
claim is made. Do not promote this stage to default.
