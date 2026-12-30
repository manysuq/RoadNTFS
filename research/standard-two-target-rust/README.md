# Actual Rust two-target native metadata producer, full research V2 grant

This stage replaces #104's opaque host byte-marker transition with a
**real staged RoadNTFS Rust producer** and verified native metadata
geometry. It is not a kernel module, a new Standard mount mode, a new
DATA sink, an actual fsync, a recovery test, or a throughput claim. The
working driver and defaults are unchanged. Standard still has the
existing single-target dirty-refusal semantics.

## Reproduce and provenance

The runner builds actual old #93 staged direct_native modules and a
separate new stage from the repository. The four baseline source
SHA-256 values are pinned in [stage.py](stage.py). No source in the
original driver or the old staging directory is edited. The root-only
V1 entry points remain restricted.

On Pi5, an official Rust compiler was unpacked into an isolated user
scratch prefix, not installed into the operating system. Rust 1.85.1
aarch64-unknown-linux-gnu, rustc commit
4eb161250e340c8f48f66e2b929ef4a5bed7c181, LLVM 19.1.7. The manifest was
retrieved from `https://static.rust-lang.org/dist/channel-rust-1.85.1.toml`
and its SHA-256 verified against the official published .sha256:
`1e7dae690cd12e27405a97e64704917489a27c650201bf47780a936055d67909`.
The two official component archives, dated 2025-03-18, were independently
checked against that manifest:
- rustc-1.85.1-aarch64-unknown-linux-gnu.tar.xz:
  `43442726ae9549bdff87984322dd0cc48207584ece41e4b042f64f919bbe96b4`
- rust-std-1.85.1-aarch64-unknown-linux-gnu.tar.xz:
  `760fa132058ed45a67d0cd7d04638fde86fd26adc563dff1a3e6d97d300446ff`.

The official installer scripts target only a newly created scratch
prefix with --disable-ldconfig; there was no sudo, rustup modification,
or host package upgrade. GCC 16.1.1 and the same previously checked
unpacked native NTFS toolset 2026.11.30 as #103/#104 supply the fixture
builder. No operating-system package was installed.

```sh
D=research/standard-two-target-rust
python3 -B "$D/run.py" --tools /path/to/ntfs/usr/bin --lib /path/to/ntfs/usr/lib \
  --include /path/to/ntfs/usr/include --rustc /path/to/scratch/prefix/bin/rustc
python3 -B "$D/run.py" --checked --tools /path/to/ntfs/usr/bin --lib /path/to/ntfs/usr/lib \
  --include /path/to/ntfs/usr/include --rustc /path/to/scratch/prefix/bin/rustc
```

Both optimized and optimized+overflow/debug-checked builds repeatedly
produced byte-identical [results.json](results.json). All source stages,
host executables, fixture images, seed and oracle buffers are in the
runner's temporary directory. They are deleted after the test; no
device path or kernel mount option is accepted. This stage publishes
only code and result counts.

## Actual versioned full native research grant

The new V2 domain separates this **research** pin from the existing V1
and RTL5 formats. The grant binds both file and parent inodes/sequence,
root sequence, the separate reserve and control identities, exact
16 MiB target/reserve lengths and fixed geometry. A separate externally
supplied expected SHA-256 binds every length-prefixed raw native field,
index ordering and LCN and the full physical expected-wire groups. The
runner independently constructs that wire from the generated native
image with Python, and the actual Rust framing re-emits and compares it
exactly before checking the external pin with the system SHA-256
implementation. A changed pin is refused. The supplied hash authority
is for the synthetic enrollment, not an instruction to trust a hash
computed from unverified mount media.

The actual synthetic fixture adds a fully initialized, separately
allocated **16 MiB reserve** and **38 × 4 KiB control** file to both #103
layouts using official native NTFS tools. The control file is a versioned
research-only marker binding the entire V2 layout with all other bytes
zero; it is **not the original RTL5 control grant, not a Linux mount
capability, and not a native journal**. All actual target, reserve and
control identity and content checks, raw external directory
I30 allocations and MFT/volume bitmaps are independent. Reserve/data
mapping and ownership are bound through the exact pinned native MFT and
run census; reserve DATA is not copied into the metadata wire and no
ownership change/swap is attempted. A real production grant must still
replace these research controls with the old-equivalent runtime
control/origin and validated exclusion checks, rather than treating this
marker as authority.

The added [grant.rs](grant.rs) is staged into the actual
`authority.rs`, reusing the exact old decoded FILE, native attribute,
allocation-run, protected stream and bystander overlap checks. In
addition it runs a complete independently constructed allocation bitmap
census over all initialized MFT records, checking every owned allocated
cluster exactly once and every allocatable bitmap bit, with only the
known sparse $Bad exception and no unsupported flags/compression.
It independently derives exact physical wire coverage of all allocated
protected metadata (including full physical padding), excluding the two
DATA streams and the exclusive reserve DATA stream. Every visible raw
logical stream and index page must equal its exact physical bytes in
that wire, while the external pin also fixes the other padding bytes.

Nested directory admission is deliberately narrow. [nested.rs](nested.rs)
reuses the old root tree walker to prove both actual direct root-to-parent
directory paths and each exact directory sequence/name reference, then
the full old target/parent/external I30 parser in a separate qualified
scope. Only the single external leaf per parent is admitted by the
first two-target `V2Owner` slice. A V1 locator's old
`is_bound_to` still requires root parent 5, and the old V1 authority
layout/shape binding is not widened. A V2 owner is not constructed until
full validated native facts pass the physical role collision check.

**Measured fixture result:** both actual layouts pass full V2 pin,
mapping, native path and allocation census checks. The interleaved
layout then **specifically fails** target-A FILE cohort LCN 23
versus the target-B parent cohort LCN 23. A validated facts object is
intentionally distinct from an admitted object. The positive
parents-first fixture has 12,973 allocated clusters; actual exact
private expected wire is 616 physical 4 KiB pages (2,523,136 bytes).
The two FILE/INDX output pairs are 23/16896 and 26/20992; the global
guard pair is 4/16383. This is the full pinned metadata union, unlike
#103's 45-page projected ordinary read set. It is not twice a full
mutable owner; there is just one expected buffer. The immutable capture
and fixture transport include redundant logical framing as validation
inputs; those are not a second mutable owner. The prior sparse single
target expected wire measured 2,475,806 bytes in a different fixture,
so the new native geometry does not require doubling that old-sized
buffer; not an apples-to-apples RAM or speed benchmark.

## Refactor: actual producer, one mutable expected owner

[union.rs](union.rs) stages into the real native `capture.rs`, using
the actual old RawFileProof / IndexProof / IndexTape, separately for both
qualified target locators, one RawGuardProof and the actual existing
LeaseBook and commit_leased operation. It owns a single borrowed mutable
expected-wire allocation in safe Rust and takes no device pointers,
retained kernel references or competing editable C aliases. Physical
coordinates resolve to one canonical wire offset. Seed and current
views must be exact at binding and admission, and the pending
predecessor/afterimage views are borrow-checked and tied to the single
lease. No code transfers a kernel pointer or adds a real FFI writer.
Those old transfer and release checks must be preserved in the future
kernel integration.

The previous private monotonic stamp/rank rule now lives in each
TargetProofV2. The bounded host batch offer tracks one outstanding
request per target (not actual page-cache dirty accounting). It requires
the selected offer before preparing an epoch and binds the exact offered
phase, target, rank and times to its single token; an older offered rank
uses that *same target's* already-published timestamp. Both offers must
drain privately before CLEAN. The other target's state never advances
because of a local epoch. The actual existing one serializer is retained
as a contract here: `&mut self` and the single global LeaseBook permit
only one active preparation; no lock is removed, and no new concurrent
or real block I/O path exists. #104's separate per-target page
stamp/pin/map admission must be connected to the genuine VFS/checked WB
path before the kernel can use these proofs.

Each prepared native timestamp successor uses the old compiled native
producer. It is compared **byte for byte** to the old full decoded
native tree/FILE producer, with complete independent successor
re-admission using actual NTFS names, references and USA fixups. Guard
successors are compared to the separate old decoded reseal algorithm.
The host test compares the **entire** resulting canonical physical
wire for every transaction to the independent Python NTFS oracle from
the older ordinary experiments; no output destination or metadata byte
comes from a writer trace. All other groups stay exactly unchanged.
This is no longer an opaque marker test. The complete generated image
itself remains byte-unchanged before/after the Rust process: all
candidate afterimages and successor observations are memory-only,
never applied to physical or virtual storage.

`publish_model` is a private **host-model** publication check. It
requires the exact requested action/token, both native successor
groups and complete observed union, then calls the unchanged private
two-group commit. Any uncertainty poisons the owner before any expected
page changes. It has no user I/O ACK method and proves nothing about
physical persistence, flush ordering, power loss or a guest kernel.
Real runtime must retain the old actual data completions, native pair
completion, physical before/readback comparison, checked block flush,
errseq and mount latch, plus actual synchronized drain of both mappings
and guard lifecycle. Do not turn a full memory comparison into a
substitute for a genuine device receipt or a new ordinary read loop.

## Verification

- All 16 actual original Rust host tests pass in both old and new stage
  (including old exact byte masks, native guard, state/ownership lease).
- An additional actual root-only V1 external-leaf fixture (the native
  allocated reserve's root entry) runs two native timestamp epochs.
  Old and new staged compiled producers byte-equal their own full
  decoded old producer, each other, and the independent Python oracle
  for both actual root FILE/INDX outputs. This verifies tested root
  single-target producer behavior, not a rebuilt V1 kernel/ABI.
- Positive V2 executes seven actual native transitions: DIRTY,
  A rank1, B rank1, A rank2, A's older rank1 (preserving A rank2 times
  with fresh USA), B rank2, CLEAN. All seven **entire wire** successor
  images byte-equal the independent native Python oracle. Old full
  decoded native shadow and successor native admission also agree.
- Five grant/initial pin refusals: bad external pin, exact logical
  boot versus contradictory separately pinned physical wire, bad
  control, stale target sequence even with separately pinned altered
  control header, changed initial captured live bytes.
- Ten private fail-closed cases: premature CLEAN with outstanding
  offer, stale observed union, wrong token, wrong target, corrupted
  second output or unrelated group, wrong requested timestamps,
  partial global DIRTY and CLEAN pair, replay. Exact expected image
  remains unchanged on failure and owner is poisoned.
- The other actual full native layout passes the full fact validation
  but refuses the demonstrated physical parent-read conflict.

## What remains before any real kernel fsync or speed measurement

The host now has a real source implementation and compiler-confirmed
native producer/independent oracle, not simply another abstract model.
The remaining gate is (1) specify and cross-validate the actual new
runtime versioned enrollment and control/origin certificates, replacing
the synthetic research marker with a genuine independent qualified
two-target equivalent of old RTL5; (2) map actual VFS target pins,
range-side/parser mappings, per-target dirty stamp/rank arrays and old
WB/extent workspace into the new one-owner Rust proof under the original
inode/WB/mount locks; (3) implement off-stack kernel ownership transfer
and const borrow/release FFI with exact sizes, old actual checked DATA
sink unchanged, same checked metadata pair/fence/readback/errseq
receipt and global error latch, both actual mappings drained before
CLEAN; (4) compile the actual kernel module/guest and run the already
specified #103 real QEMU exact full-image/native readonly/clean reopen,
fault and single-target regression gates before matched concurrency
benchmarking. No runtime or build system kernel patch is included
yet. Pi now has a verified standalone host Rust compiler, but not the
matching kernel/guest build+QEMU execution setup; the earlier cloud
resets are not a reason to bypass actual kernel verification.

No default changes, no main merge or physical disk use, no native
recovery or real throughput assertions.
