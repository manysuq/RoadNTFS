# One native S and fixed one-page DATA route

An isolated positive ordinary-operation experiment on #54, using the
explicit `RTJXGEN1` / `RTJXMD01/HD01/CK01` private registration/record
version. Earlier compact #34 already proved the principle of selected
S/F on a different fixed geometry and direct O_DSYNC route. This is
not two unrelated binaries, a second generic WAL behind an S digest,
or a claim to have ported all #49 generic F.

* One ordinary buffered inode writer and writeback iterator select
  either native S ownership exchange or **F1** retaining exactly one
  currently selected physical page. Actual native logical lengths and
  matched partial EOF rules come from #54. Existing mount-local parser,
  complete ownership/bitmap audit, native SI stamp and selected
  whole-target digest apply to both families.
* Reserve two OLD+NEW 8-KiB banks in existing private control pages
  12..15 (registration starts at 16). Chosen generation parity derives
  the bank, not an external LBA. The single canonical D descriptor
  adds family, logical first VCN, old CRC and aggregate OLD+NEW CRC;
  D.sum continues to bind the new payload. F1 preserves the geometry
  portion of the mask while validating the content timestamp rank.
* F1 first retires preceding pending S, verifies its exact current
  selected cached native allocated span, checks complete native OLD
  against the already selected page CRC, and composes complete NEW
  from the same immutable dirty-page source, including exact hidden
  EOF suffix. WAL OLD+NEW -> fence -> D -> fence -> native coherent
  DATA HOME -> fence -> both native FILE HOME records -> fence -> C
  -> fence, before the successful writeback/fsync. Native FILE USN
  still follows content epoch for both records; reserve visible
  timestamp is not changed. No second layout generation optimization.
* The bounded chooser `joint_policy=0` (default) retains ordinary S;
  1 permits F1 only on explicit relative-coordinate capacity or
  **future** native FILE encoding capacity; 2 preferentially chooses
  F1 for one-page windows, retaining S for all others. Existing native
  old FILE proof failure, invalid geometry, audit failure, ordinary
  I/O, nonzero unknown record slack or multi-page capacity failure
  is not a fallback. The capacity-only path distinguishes future
  ENOSPC from any current-layout inconsistency and reruns the same
  complete expected FILE proof; no F decision after failed publication.
* The new reader recognizes a **clean** selected F1 D, verifies the
  actual bank contents against D and the selected native DATA against
  NEW, and still recomputes the complete logical digest. A selected F1
  with unclosed H or lagging C is explicitly refused before any
  attempt to recover. This ordinary pilot has no interrupted-write
  qualification or relabelled production guarantees.

## Verified ordinary mixed and actual capacity selection

One identical compiled module (SHA256
`4cd60f1fcba9cd5dd658ab94fb3d3ea14468ea29e037007fb7aa07d7be62e5e9`)
in five independently generated 128-MiB native images. Actual target
and reserve start with 3 and 2 native physical extents respectively,
shared or separate MFT groups. Each guest has two writing mounts and
two no-edit cold reopens, native mtime/ctime deliberately decreasing
with application rank, no growth beyond logical EOF, plus an independent
stock ntfs3 read-only full-file handoff. One ordinary buffered
pwrite/fsync interface for both selected routes. Partial EOF seeds
retain distinct nonzero hidden physical suffixes as in #54.

| Target/reserve allocated pages | Logical remainder | Source/policy | S / F1 | pwrite / fsync |
|---|---:|---|---:|---:|
| 1537/47 | aligned | borrowed/prefer F1 | 3 / 4 | 8 / 6 |
| 4099/83 | 777 bytes | borrowed/prefer F1 | 3 / 4 | 8 / 6 |
| 1537/47 | aligned | borrowed/capacity only | 17 / 17 | 34 / 34 |
| 4099/83 | 777 bytes | borrowed/capacity only | 17 / 17 | 34 / 34 |
| 4099/83 | 777 bytes | staged/prefer F1 | 3 / 4 | 8 / 6 |

The prefer-small trace actually selects SSFSFFF; F includes a page
previously exchanged by S, both EOF and unaligned overwrites. For the
capacity-only traces, the independent literal ownership/FILE builder
predicts 14 S, 10 F, 2 S, 7 F, 1 S; the kernel logs exactly those
publication families and reasons. The first F in both occurs at epoch
15: the proposed native target would have 33 physical runs (limit 32).
F1 retains both current logical owner schedules and applies the
application write in place. The ordinary later rewrite of the last
accepted swapped VCN releases compact run capacity, and returns to S.
This is a demonstrated **native capacity** fallback, not an observed
relative-coordinate-capacity fallback (the latter branch is defined but
not needed by these traces). No EIO or unsupported current-owner fallback.

All five complete final images match the independent literal physical
oracle including *every* byte of OLD+NEW banks, canonical H/D/C
replicas, selected whole-vector digests, actual native FILEs and their
SI, target and private reserve, native guards, allocation bitmap and
all bystanders. The oracle independently selects families using the
actual native run and FILE byte envelope, constructs every DATA image,
native record, bank and checkpoint, then compares the actual
chronological kernel route/checkpoint log and the full physical output.
No result is inferred from a hash of the same disk alone. All 5
stock RO complete-file handoffs also passed without changing images.

Total mixed ordinary evidence: **92 pwrite, 86 fsync, 43 S and 46 F1**
(34 native-capacity F, 12 preferential small F), 20 ordinary mount
cycles on the five images, 5 stock readback. No performance claim.
Bounded one-page F only, no generic F/S merge across arbitrary
inodes, resizing, allocation or real-media trust. Default S-only
regression also passed below.

[Full verified mixed rows](ordinary.json).

    python3 research/s-joint-f1/joint.py --out /absolute/new/build/s-joint
    make -C "$RK_SWAP_MODULES/build" M=/absolute/new/build/s-joint RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" modules
    python3 research/s-joint-f1/positive.py --s-module /absolute/new/build/s-joint/rust_ntfs.ko
    python3 research/s-joint-f1/positive.py --s-module /absolute/new/build/s-joint/rust_ntfs.ko --case 1 --staged


## S-only regression on the same new mixed format

With joint_policy=0 and that *same compiled binary*, the #54 ordinary
aligned 1537/47 and 4099/83 profiles and partial 37/777/2049-byte
EOF cases all passed. In particular the 4099/2048 native partial
profile still makes the full 2047-page S selection; the complete
128-MiB byte oracle includes untouched (zero) F banks, so accidental
F publication cannot masquerade as S. Five additional native images,
40 pwrite / 30 fsync, 35 S decisions, 20 Road mount cycles and 5
stock RO complete-file handoffs. Exact DATA, SI, hidden suffixes,
private control and unrelated bytes.

Total verified positive stage: 10 volumes, 132 pwrite, 116 fsync,
78 S / 46 F1, 40 ordinary mount cycles, 10 stock native readbacks,
10 complete independent physical postimages. No physical-device
or interrupted-state qualification, no throughput inference.

[Default S-only results](s-only.json).

    python3 research/s-joint-f1/regression.py --s-module /absolute/new/build/s-joint/rust_ntfs.ko
