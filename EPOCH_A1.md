# Experimental v3 atomic commit epoch (A1)

Independent branch based on M10 `fc126e38a8f7d1ec1b5ba49e7a8480a90b792f2e`.
No host kernel installation, module load or host filesystem mount. All actual
proof is a separate private QEMU guest using regular synthetic NTFS clones.

## Mode and guarantees

`experimental_redo_async_init,experimental_redo_epoch` initializes a zero
private redo anchor as incompatible v3; subsequent explicit
`experimental_redo_async,experimental_redo_epoch` mounts/replays. v2 and v3
magic are distinct; never reinitialize nonzero anchor. Initial v3 rejects the
v2-only direct marker FUA and borrowed-input mode flags. Ordinary singleton
writes in v3 use one-member certificates, preserve prior fixed-map DATA-only
constraints. No metadata mutation, mmap/splice, resize, or native automatic
private-log recovery claim. Native clean handoff only after private replay or
successful clean drain.

A1 groups two actual O_DSYNC synchronous original callers of the same inode,
including different FDs with matching process/signal/credentials/flags/ioprio.
Both requests must be disjoint aligned complete allocated ranges, sum ≤128 KiB;
no cross-inode locking yet. Two exact logical/physical plans independently
validated in Rust, disjoint physical targets checked. Every descriptor and
complete payload write completes first, then one payload flush, one ordered
first-slot v3 group certificate with ordered member descriptor CRC list, one
marker flush. Live record count increases **only after** certificate durability.
A persistent error returns EIO to both callers with terminal latch, no independent
fallback. Before attempted I/O unsupported preflight may fall back to original
singleton paths. A complete unacknowledged epoch after ambiguous postflush
error may survive; no partial member commit. Whole group retirement only,
checkpoint immutable prefix plus retained suffix, no slot reuse before durable
tail. Recovery validates entire committed history and each exact fixed NTFS map
before replay. v3 group first low traffic timer starts even if two records
appear simultaneously. Overlap requests use singleton control, no silent merge.

## Proof and artifact (final initialized-scratch build)

* Kernel config 7.3.8-arch1-1, clean Kbuild/MODPOST/BTF, no warnings. Module
  SHA256 `7b2baf74e775416d0be1ecf1add2958eaac3dbc6920f3d565ed7da5e19d2d4b5`.
* `tmp/epoch-model-with-fixtures.log`: full pure parser/redo regression 139/139,
  2 historical ignored, four v3 tests including pair append persistence cuts,
  wrong format, partial-retire/gap refusal, immutable prefix/suffix + wrap.
* `tmp/epoch-suite-initialized.log`, raw root `tmp/redo-epoch-suite-f8gk05ea`:
  actual options/mode refusal, two distinct FD nonadjacent 32KiB callers both
  durable ACK, one cert binds exact two descriptor CRCs + 16 physical data
  postimages, old raw home before cut and exact native NEW after recovery.
  Second-member payload and marker actual EIO: both callers error no marker,
  native OLD. Actual block guest trace both payload WRITE completions → one
  payload flush → sole marker WRITE success → postflush EIO: complete unacked
  group valid, native exact NEW. Worker home WRITE EIO after both ACK: 15 new /
  1 old affected physical blocks; tail WRITE EIO after both ACK: all16 new but
  old tail retained. Both exact group replay and native NEW. Clean wrap 32
  durable records, 16 actual groups/32 members, exact raw and native drain;
  overlapping control no group and complete last singleton version.
* `tmp/epoch-v2-control-initialized.log`, root `tmp/epoch-v2-control-g1q2och0`:
  representative actual M10 v2 FUA max ACK/cut exact32 postimages, v2 reserved
  group bytes unchanged zero, exact native recovery. v2 compatible.
* Initial proof `tmp/redo-epoch-suite-ip4b3lp_` independently verified by peer;
  final build differs only new pair verification scratch/bitmap initialization,
  full actual suite repeated on final module. Earlier harness-only assertions
  (arrival order permutation and missing printed numeric Kmsg) preserved;
  final clean test prints exact counters. No driver safety bypass.

## Matched performance protocol

`scripts/epoch-bench.py`: same previously validated seed1/32 regular images,
2×32KiB nonadjacent same-inode different FD per pair, first/warm and 16
repeated pairs, per-caller O_DSYNC pwrite+fsync+syncfs, final close/unmount
included. Four modes v2 singleton, v3 singleton, v3 actual grouping, native
stock ntfs3. Fresh independent randomized clones; exact final payload,
allocation bitmap and mapping, private anchor/raw outside log for Rust modes,
native RO reopen. Actual group cardinality and request P50/P95/max reported;
no assumed grouping, no excluded slow sample, no equivalence claim native
pre-ACK crash guarantees. **Serial single-caller durable write parity is a
separate problem**; concurrency amortizes two barriers per epoch, not per
member. A2 multi-owner locking and A1b group payload completion batching are
separate future steps; no new speculative metadata path in this proof.
