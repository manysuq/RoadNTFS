# Independent Rust/C writer lifecycle audit (source only)

Checkpoint bd4236e1a86d20bdfbab6aeae2459cfedbec19d1. This is a read-only audit
of the exact [staged normal-contract shadow](../standard-session-shadow/README.md)
and original narrow Standard candidate. No production or staged writer
changes, no fast option, no altered defaults, no Strict/E2, no new mount
or real device. Native host short-lock/private-backend demonstrations do
not make this kernel path a strict terminal owner.

The source audit regenerates fresh staging from the existing pinned
manifest (54 staged source files) and checks 52 reported source anchors,
including manifest and final audit report. It checks concrete call edges,
state/lifetime conditions and ordering, not formal whole-program
reachability, Kbuild, kernel runtime or benchmark. See
[results.txt](results.txt) for exact generated file/line references.
References are to the fresh exact shadow stage, not unstaged production code.

## 1. What is actually Rust, what is not

The Standard fixed-DATA writer is **not** a Rust per-BIO submit loop.
Rust constructs and validates native logical-to-physical mappings,
audits protected/native ownership and its exact snapshot, and provides
cached reader/range lookup through FFI. Actual borrowed-folio transport,
block-buffer locking, BIO submission, completion and checked flush are
C's wf_data/standard_publish_locked. Removing a repeated native Rust audit
does not remove lower I/O, flush, per-member checks or C buffer preparation.

| Anchor | Actual role / constraint |
|---|---|
| parser.rs:5243 rntfs_cache_file; :5168 cached_mapping | An inode's C-owned allocation stores a CachedFile header and trailing initialized Run array. The synchronous FFI view borrows the pointer, checks alignment, supported capacity and count<=capacity. It relies on C supplying a live initialized immutable allocation of the right byte size. The borrow cannot escape the call. |
| parser.rs:7920 rntfs_lab_cached_alloc_piece | This is **cached**, no disk I/O, no fresh MFT/bitmap read, no caller allocation length. It checks full initialization and logical EOF, plain nonresident mapping, non-sparse aligned extent and range within Volume geometry, then returns physical byte offset and remaining span. RunStorage::from_offset (parser.rs:325) performs partition_point over runs; bounded binary search, not full native census or constant-time per-run lookup. |
| parser.rs:603 data_attr_observe; :2887 new_with_storage | Writer/native proof rejects attribute lists and reparse points, but the general reader can construct listed-file mappings. The lab cached-piece helper itself does not test the listed bit. Current narrow Standard depends on independent complete native proof, not solely on that helper or reader cache. |
| guest_swap_rust.rs:674 rntfs_native_origin_derive; :290 typed_audit | Native origin derives exact bounded spans from fixed enrolled MFT groups after USA fixup, target/reserve identity/sequence, native ordinary stream, full initialized sizes and exact physical extents. Audit checks protected target/reserve/control/native metadata ranges, allocation bits, every used MFT record and bystander overlap. Rejects attribute lists/base-extension records in this narrow proof. |
| guest_swap_rust.rs:530 census_snapshot; :611 rntfs_typed_audit; guest_swap_kernel.h:146 origin_audit | Invalidate saved validity before entering Rust audit; mode 2 hits require exact live canonical MFT bytes against immutable schedule, full fixed context and current bitmap bytes. Changed evidence triggers full capture. A post-mount replacement is nevertheless refused by C Standard (stats[4]!=1 sets census_valid=0 and returns EUCLEAN). Thus replacement snapshot cannot silently replace a Standard session. |

Consequences for a future fast path:

- **The cached resolver must not become the certificate.** Complete
  independent native qualification shows the reader cache corresponds to
  the target physical ownership map, not the mere existence of a Rust
  pointer or successful first run lookup.
- For a new typed authority FFI, prefer an owned bounded immutable map
  or range view, not preserving borrowed Rust slices across calls.
  Pass actual C allocation byte length into a checked Rust mapping
  boundary and validate matching supported capacity/header, initialized
  count, alignment and plain/unlisted target properties before making a
  slice. Current caller-side exact parser_bytes checks are necessary
  preconditions; the new interface must not pretend the existing resolver
  independently proves memory length. This is a hardening prerequisite,
  **not an allegation of an observed current overrun**.
- A direct bounded VCN array can avoid repeated run binary search and
  linear rphys origin search for this fixture only. Per-member logical
  scope, physical collision, folio pins, lower completions and flush
  persist. General extent maps, allocation, namespace, timestamps,
  sparse/compressed or listed targets need distinct algorithms/proofs.

## 2. Concrete identity/lifetime chain in actual staged writer

At mount (vfs.c:6353, standard_kernel.h:150), rntfs_open constructs Volume;
external native enrollment, clean native initial home/control state,
native origin, native empty log and full exact ownership census must
succeed before standard_setup/root publication. No existing journal/redo
attached; setup rejects the reserved custom recovery marker in this
no-journal configuration. Shadow receives a fresh in-memory mount
incarnation but no qualified target map yet.

rntfs_init_file (vfs.c:897) allocates target-specific parser_bytes and
initializes CachedFile with validated record/lookup or fresh native
record. rntfs_iget (vfs.c:993) reuses the same inode only with matching
native sequence; mutable mounts do not request large read-only folios.
Target data->typed_epoch copies mount typed_epoch. The ordinary typed_map
(guest_swap_kernel.h:340) checks target record and sequence, plain regular
nonresident data, exact parser_bytes and no expanded parser charge, nlink,
immutable logical size, data and mount epoch, and first physical extent
against native origin.

The writer route (vfs.c:4447) unconditionally dispatches to
typed_buffered_write_iter. That function (guest_swap_kernel.h:480) checks
synchronous aligned bounded whole-page request, state, target and epoch
while holding inode_lock and mount write_lock, then **igrab** pins
exactly this inode in mnt->typed_pin on first admission. It sets
write_verified; then releases mount write_lock before the ordinary
pagecache write and any folio waits. write_verified therefore means
dirty-page admission under the earlier typed map check, **not completed
full writeback qualification or persistence**. Buffered normal write
returns volatile accepted bytes; sync writes invoke generic_write_sync.
An initial lazy shadow map at first writeback is valid only after the
actual full original oracle passes. No lower BIO must be issued on
write_verified alone.

writepages (vfs.c:4996) captures each exact folio and member's file_state
pointer, inode owner and sequence under shared buffered_wb_lock, holds
folio ref, sets writeback, then unlocks. Actual typed_buffered_commit
(guest_swap_kernel.h:859) rechecks pin==inode, write_verified, typed_map
and current epoch, every captured member's file_state==current d->parser,
current identity, logical bounds/order and exact current folio mapping/
size/WB state. For borrowed source it requires uptodate and not dirty.
Only then calls standard_publish_locked, the old complete native validator.

The shadow's map-build and prediction run behind that chain, on pinned
inode, owner + sequence, current mount scope and legacy full native
audits. It owns a physical map value array, no borrowed Rust slice and no
new raw pointer retained into Rust. Existing pin and frozen epoch protect
the present narrow route. On shutdown sync first while admission can still
drain, then under write_lock revoke shadow, set closing, clear typed_pin/
typed_ready; drop inode ref outside lock. VFS kill_block_super finally
tears down pagecache, and rntfs_evict_inode finally frees CachedFile. New
shadow owns no BIO callbacks, delayed workers or independent folio refs.
Existing teardown requirements still apply.

### Actual adjacent-source counterexample: pointer identity is insufficient

The retained non-Standard typed_publish_locked (guest_swap_kernel.h:623,
with actual commit near 804) explicitly does an **in-place** copy of
future mapping into the same allocation:

    memcpy(data->parser,future,mapsz);memcpy(mnt->range_side,w->next,RMASK);
    data->typed_epoch=++mnt->typed_epoch;

The pointer remains equal while run content and logical physical mapping
change. This path is not reachable through the current Standard
typed_buffered_commit dispatcher; current shadow is not broken by its
presence. It is a concrete counterexample to using pointer equality or
inode pin as a future general writer's stale-map discriminator instead of
an explicit map-generation lease.

Any future mode allowing layout or native metadata changes must
synchronously revoke/demote certificate **before the first lower mutation
or parser publication**, not merely after a new epoch becomes visible.
A generation bump at parser memcpy alone is too late if a lower mutation
has already started. Initial certificate must bind fresh mount/backing
scope, exact target owner/sequence, parser object + byte length, logical
size, controlled map-generation/epoch; immutable map built from full
native audit in same qualification scope. Only recognized fixed DATA
leave it valid. No pointer reuse or monotonic counter by itself proves
metadata reclassification cannot occur.

## 3. Lock ordering, actual DATA sink, and durability

Actual kernel Standard remains synchronous while holding mount
write_lock, unlike the independent native host short-lock prototype:

- User writes: inode_lock -> write_lock for admission; release
  write_lock **before** generic_perform_write. write_begin takes locked
  folio, waits outstanding writeback, then may take write_lock to fill.
  rntfs_buffered_fill_locked refuses borrowed WB folio mutation. There is
  no mmap, splice-write, direct writer, fallocate or metadata/resize
  interface in this staged contract. Native SI timestamp update is
  deliberately disabled in write_end.
- Writeback: buffered_wb_lock -> folio selection and writeback ref;
  no mount lock while acquiring folio locks; folio unlocked only after
  writeback bit set. typed_buffered_commit -> write_lock; no inode_lock
  acquisition by WB. wf_data locks sorted block buffer heads, verifies
  exact physical positions, copies borrowed source pages and submits
  ordinary BIOs. All submitted spans have completion callbacks and are
  waited even if one fails. BH cache statuses validated/invalidated,
  resources released only after all completions. No mark_buffer_dirty
  in this sink.
- standard_publish_locked: original full home/controls/origin census and
  per-member live resolver always precede prospective lease attachment,
  wf_data, checked fence. It returns fence error; only successful current
  shadow fence state can count shadow publication. typed_buffered_commit
  records error/success while holding write_lock then releases it and
  **only then** rntfs_buffered_release_batch ends folio writeback and
  drops captured refs. A concurrent user write waiting on WB cannot change
  borrowed source bytes before lower fence outcome.
- rntfs_fsync (vfs.c:4556) locks inode, waits file_write_and_wait_range,
  checks mount error under write_lock and propagates failure. Actual
  per-batch fence is in Standard publication, not a separate unconditionally
  issued empty-file fence; buffered fsync waits range and all its checked
  writeback. No claim of atomic multi-page overwrite or persistence on
  device firmware ignoring flush. A failing lower operation may have
  modified approved DATA, not rolled back; mount latches failure and
  errseq rather than retrying.

**Do not release the current kernel write_lock solely because the host
model used short gate critical sections.** Refills/read paths take it
around parser and coherent disk reads; original sink and mount-owned
work arrays, shadow map state, error latch, buffer-head lifetime and
teardown rely on serialization today. To move lower work outside it,
design explicit independent ref-counted batch ownership, typed terminal
admission/reservation before submission, buffer/coherent read visibility
and drain semantics; prove lock ordering across folio locks, WB lock,
authority lock, BH locks, completion callbacks and reclaim. An
asynchronous lower gate with real terminal ownership may be useful later;
no such integration or hierarchy is proposed as an already safe
implementation.

## 4. Invalidation boundary and honest coverage

The staged operation table refuses namespace create/delete/link/rename and
setattr/time/resize before journal-dependent mutation; journal is absent.
Raw and redo lower write helper entry bodies return EROFS immediately.
Write and writeback dispatchers return typed routines unconditionally:
inherited alternate code remains in source, but these explicit call edges
do not call it. The staged shadow's typed commit never calls
typed_publish_locked described above. Freeze rejects when typed_ready;
reconfigure rejects; changing shadow request on active superblock
rejects. Shutdown uses standard_shutdown, not non-Standard typed worker.

This is strong source evidence for narrow intended route,
**not a linked/kernel dynamic proof that every mutating API or lower
alias is impossible**. Future kernel build review must include actual
emitted object/call graph and module options; actual supported QEMU
must independently test denied writes, unexpected lifecycle transitions,
device errors and all raw/native postimages.

Common rntfs_latch_write_failed_locked now revokes shadow before setting
terminal failure bit; writeback error helper sets mapping errseq and sb
errseq. Source contains many additional direct write_failed setters in
inherited other paths (listed with line numbers in results.txt); they
are not all established as reachable today. A single common latch hook
must not be presented as comprehensive invalidation when enabling broader
metadata/redo/ordinary writing later. Add explicit pre-submit invalidation
for every mutable route, not only failures; account pending mutations
through completions. Review observed read/refill errors too: current
refill latches EUCLEAN while other DATA read errors can return directly.
Future authority/error policy must explicitly decide which errors
invalidate session and fail closed on ambiguous metadata/lower/device-state
observation, not equate every non-latched read return with preserved
qualification.

No lower raw writer on a real ordinary Linux block mount is excluded by
these C/Rust call edges, holder, driver-name check or nominal geometry.
The stronger strict contract still needs private terminal-backed object
and explicit typed submit provenance covering every mutable request/
control path and all lower completions. For the separately labeled ordinary
mount assumption, any external raw administrative mutation is out of
contract; do not silently promote that assumption to stronger guarantee.

## 5. Next measurable staged increment

The shadow-only mode is the correct immediate integration boundary.
Require real exact signed Kbuild and independently validated virtual
native images, not further speculative relaxation of the writer.
When lab is available:

1. Build pinned 7.3.8 kernel module and verify real C/Rust ABI, compiler
   diagnostics, stack/context and actual reachability. Include typed inode
   materialization, repeated reopen/refault, rejected metadata/mmap/append/
   direct operations, freeze/reconfigure, clean unmount and error teardown.
   Check old live validation still executes for every shadow publication
   and mismatch invokes no BIO; no live raw mutation test on real devices.
2. On fresh identical synthetic native seeds run baseline and shadow
   with full independent native/original-image DATA oracle, stock RO
   readback and checked EIO. Count normal map build, exact old comparisons
   and prospective hits; separate expected old-oracle rejection from
   preflight failure before prediction. Verify reopen never inherits
   authority, correct folio completion/error status, no stale identity
   reuse after remount. Current shadow counters do not count every
   preflight reject as mismatch, as they intentionally count specific
   independent-validator comparisons.
3. Only a separate approved normal-contract fast research candidate with
   complete invalidation coverage under that declared assumption, or
   a truly private terminal backend in stronger contract, may conditionally
   amortize full native scan. Keep original unchanged full exact fallback.
   Before timing, prove same data/checked-fence/ordinary recovery contract,
   independent native oracle and all EIO/error paths. Compare matched
   workloads and report mount, pwrite/fsync/drain separately. No acceleration
   prediction from this source inspection.

## 6. Recovery status and reproducibility

Pi ordinary HTTPS retrieved 152 official detached archive signatures
and independently validated exact pinned keyring SHA and OpenPGP primary/
subkey fingerprints. Same keyring cached in cloud also matched SHA and
its transferred signature verified against pinned fingerprints. Useful
durable recovery prerequisites, not restored compiler. Other signatures
still require each corresponding exact package bytes and independent
verification. Fresh exact 73 MB official Linux headers package GET from
cloud archive and official Umeå archive mirror both timed out (curl 28).
Pi connector has no supported large binary file-transfer endpoint; no
inappropriate public file-share or manual upload-URL workaround, unsigned
package, VM on Pi. Recovered keyring/signature archive saved privately for
later continuation; no Kbuild or QEMU occurred in this stage.

Reproduce this source-only audit on authorized development scratch:
~~~sh
PYTHONDONTWRITEBYTECODE=1 python3 ../standard-session-shadow/stage.py --out /scratch/new-shadow
PYTHONDONTWRITEBYTECODE=1 python3 check.py /scratch/new-shadow
~~~
Stage output must be a fresh nonexistent path. Audited exact stage
manifest SHA-256:
c0069bd55de642a2d6f127611cac2d594cf24214883ba9f9c559b1e8a580f136.
check.py SHA-256 75fae6681f0b5550148b571dd6ba14e3f2bec8bb58f38a629f97d6179ba54e20;
results.txt SHA-256 86255a093457970b009f6e14761f421ab1ee02d9a59afcd07985859ed4eae358.
Pi source-only PASS, 52 anchors; no driver execution, no speed
measurement, no claim of real Kbuild/runtime, no fast-path promotion.
