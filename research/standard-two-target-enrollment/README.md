# Enrolled initial-only two-target Standard: actual parser and off-stack FFI proof

## Result and boundary

This completes a narrow **host-executed admission/ownership/plan/candidate
chain** from a new separately versioned control enrollment, through the
actual old RoadNTFS native parser and old origin resolver, the new full
native grant, unique off-stack Rust owner/const lease, and a compiled C
per-target pin/map/stamp/plan adapter. It follows #105, whose synthetic
marker did not yet provide the old RTL5 initial-control checks.

There is still **no enabled kernel two-target writer**. No actual
fsync/ACK, kernel-module build, device write, persistence, crash recovery
or throughput is claimed. The actual original `vfs.c`, checked DATA
sink, lock scheme and original RTL5 entry points remain byte-identical.
The new stage adds one Rust module and one C Kbuild object, and adapts
only the new research native proof. The staged C adapter is deliberately
pure qualification/planning: there is no submission or actual
retirement/ACK interface. The old VFS mount never selects this mode.

## Reproduce

```sh
D=research/standard-two-target-enrollment
python3 -B "$D/run.py" --tools /path/to/ntfs/usr/bin --lib /path/to/ntfs/usr/lib \
  --include /path/to/ntfs/usr/include --rustc /path/to/scratch/prefix/bin/rustc
python3 -B "$D/run.py" --checked --tools /path/to/ntfs/usr/bin --lib /path/to/ntfs/usr/lib \
  --include /path/to/ntfs/usr/include --rustc /path/to/scratch/prefix/bin/rustc
```

Actual Pi5 runs in both configurations produced exactly
[results.json](results.json), using original GCC 16.1.1 and the previously
verified native NTFS toolset 2026.11.30, and a verified isolated official
Rust 1.90.0 aarch64-unknown-linux-gnu scratch toolchain (rustc commit
1159e78c4747b02ef996e55082b704c09b970588, LLVM 20.1.8).
The existing whole parser contains code using is_multiple_of which was
not stable in the previous 1.85.1 host compiler. The official manifest
`channel-rust-1.90.0.toml` SHA-256
`489c19f20d331765ab2835661eb546de90f6446a107a8db83045e7371e45cae2`
was verified against its official .sha256, and the 2025-09-18 archives
were verified against that manifest:
- rustc-1.90.0-aarch64-unknown-linux-gnu.tar.xz:
  `4e1a9987a11d7d91f0d5afbf5333feb62f44172e4a31f33ce7246549003217f2`;
- rust-std-1.90.0-aarch64-unknown-linux-gnu.tar.xz:
  `4952abb7d9d3ed7cea4f7ea44dcb23dc67631fae4ac44a5f059b90a4b5e9223f`.

Only the new user-owned scratch prefix was populated, with no system
package updates, Rustup changes, sudo or ldconfig. The actual stage
`parser.rs` type-checks as an ordinary non-test library using the
same source selected by the kernel Kbuild, with no host publication
symbol under that configuration. The runner also compiles and links
that actual parser with the actual C adapter and read-only host
callbacks. It runs the 16 original pure native tests on both old and
new stages and the actual single-target root regression. It does not
claim a full existing parser `--test` build: the original
native_origins.rs test code on this historical stage still calls the
updated Map::parse with its older two-argument API, not changed here.

The original cloud computer was attached once; it had no prepared
QEMU executable, Rust compiler, /dev/kvm or matching kernel/guest
sources/toolchain. Real kernel qualification remains separate; no
substitution of Pi host measurements for QEMU measurements.

## Initial control and independent origin trust

The old ordinary RTL5 route resolves lab-control.bin through the
native root index, reads its immutable enrollment slot by native file
identity, checks an externally trusted digest before using profile
fields, and compares native boot, control FILE, target/reserve and
primary/mirror guard homes. It checks all initial canonical replica
pages and zero unused banks/padding. It derives complete bounded
physical origins from immutable raw FILE groups, not from claims
or decision addresses. Those are the constraints reproduced for an
explicit distinct, initial-only E2 research enrollment, rather than
trying to reinterpret the old RTL5 record as two targets.

The new staged E2 envelope is ST2ENR01/version 3, 25,348 bytes plus
padding inside the explicitly allocated 38-page control stream,
starting at page 16. There are two external pins: SHA-256 of the
fixed canonical enrollment and SHA-256 of the independent full
native V3 seed wire. This avoids a hash cycle. Both are given from
the trusted test enrollment, never taken from the media as trust.
The only real kernel caller that could later use it must supply both
pins from its privileged read-only external enrollment table; this
stage does not install an initramfs pin loader or general disk
enrollment mode.

The envelope includes exact fixed target and reserve byte budgets,
both file and both parent inode/sequence pairs, root sequence,
exclusive reserve and control identity, independently resolved first
physical origins, the actual boot bytes and the complete 4 KiB
control FILE group, primary/mirror guard and three origin FILE
groups. The first six full-group coordinates are distinct and checked.
Each physical origin comes from the independent full raw census;
every mapping run is validated, not just its first hint. The reserve
has the original fixed 2,048-page (8 MiB) limit, and the targets
each have 4,096 fully initialized pages. The 38 control groups
must be one contiguous native extent.

Pages 0/1, 4/5 and 8/9 are exact separate initial replicas using
new E2 domain tags, cookie and CRC32. Every other control byte
outside the enrollment and its CRC is zero, including all unused
banks and padding. No decision or journal transition is defined.
The envelope is hash-checked before interpretation, then independently
compared against every actual validated native field and full group.
The full native V3 wire and its logical-field descriptor framing are
re-emitted and verified before native lookup. The FFI independently
reads the actual native UpCase through the existing parser and
compares its bytes, resolves the native root control with the same checked
index walker used by `rntfs_index_lookup` (bounded to the E2 profile),
validates identity/seq/type/one link/size,
and reads the actual enrollment with `rntfs_file_read`. Exact
control and full native grant checks precede any current physical
capture. All actual captured pages, independently read through the
original read callback, must exactly match the pinned initial union.
There is no dirty recovery route and no relaxation of the native
owner/census checks.

The fixtures are newly generated 128 MiB regular temporary images.
Official native NTFS tools allocate both target files, the distinct
8 MiB reserve, padding FILEs to keep reserve/control native FILE
groups independent, and the real control extent. The generator
initializes only that already verified allocated control stream of
the **fresh synthetic regular seed image**, as old RTL5 does, after
checking its exact native extent and local regular-file/inode/size.
It verifies the complete raw MFT and guard did not change during
the initial seed construction. The host test opens the final
image read-only into a memory reader; all device write and flush
callbacks are denied and counted. No successor is applied to
storage. Seed-image SHA-256 remains exactly unchanged after each
test. Two extra synthetic variants with independently pinned but
noncanonical bank/identity bytes verify fail-closed admission, not
just mismatched digest denial.

## Actual independent parser and C/VFS adapter

The runner uses the actual old `rntfs_open` on the generated native
image. On the positively enrolled layout, each old
`rntfs_native_origin_derive` call is exercised independently for
A+reserve and B+reserve with the exact native raw FILE groups.
Both resulting entire old OriginState stream maps match the new
three full native origin descriptors down to logical sizes, run
count, VCN, LCN and lengths.

The actual old `rntfs_cache_file` builds all three immutable parser
mappings. The pure C adapter in [adapter.c](adapter.c) binds only
each qualified target's exact file identity, sequence, size, opaque
pin cookie and corresponding cached mapping. For every page of both
targets, and separately every reserve page, the actual old
`rntfs_lab_cached_alloc_piece` result is compared to the appropriate
independent native origin address AND remaining extent length. There
are 10,240 such actual page comparisons: 2 × 4,096 + 2,048.
Cross-cache and cross-pin claims are refused. The pure adapter only
keeps one distinct 4,096-entry rank/ticks table per target, independent
rank, and a checked sorted batch plan. It binds a target's own rank/ticks
to the existing native producer, including an older page drained
after a newer rank. C output, stamp and adapter allocations are
checked for overlap with shared expected owner/seed and each other.
The host exercises it serially (the original lock contract); it
does not acquire an actual inode reference or hold a real kernel
lock. Actual `igrab/iput`, parser-state lifecycle, VFS WB and
errseq propagation remain a caller's kernel obligation.

The entire actual parser source (including the old checked DATA
sink exports) compiles for host with the new source, and the pure C
adapter is compiled both as normal C and as host proof. The stage
adds `standard_v2_adapter.o` to an isolated Kbuild output and
[st2_ffi.h](st2_ffi.h) declares/size-checks the exact 64-bit C ABI;
the isolated Rust Kbuild result and its remaining limits are in [STACK.md](STACK.md). The staged `vfs.c` adds only one include for the new guarded read-only
comparison callback; `guest_swap_kernel.h`, `standard_kernel.h`,
`pool_map.h`, `direct_writer_kernel.h` and `ordinary_kernel.h` remain
**byte-identical** to the old stage. No runtime invokes these new APIs,
no lock is removed, and no existing DATA function is modified or called.

## Off-stack ownership and receipt boundary

The new V2/V3 Rust owner is constructed directly into separate
fresh, aligned, validated off-stack storage using fieldwise in-place
initialization (no full 8 KiB pending page-pair object on kernel
stack). It retains const views of the pinned seed, stable immutable
index descriptors/physical plan, and a single transferred writable
expected buffer. The FFI checks complete input ranges against all
mutable allocations, validates parser/state and exact sizes, and
stores a protected-range list for subsequent calls. Inputs are
trusted C-owned kernel allocations, not user pointers; bounds/alias
checks cannot turn arbitrary pointer lifetime into safe Rust.

The caller supplies stable external seed, descriptor and binding
workspace allocations and transfers the unique current buffer only
after native admission and exact read capture. No C mutable alias
to that buffer is allowed until release. An active lease exposes
a single token-bound const candidate/predecessor view, only while
the original serializer is held. Callers must consume/destroy all
raw views before abandonment or the future actual receipt check;
the test verifies duplicate borrow, wrong token, aliased observed
buffer, release while pending/borrowed and double release are refused.
Rejection checks examine scalar header fields without borrowing
the mutable owner while a C const view may exist. Abandon clears
the lease and poisons; release drops the unique Rust owner and
hands back precisely the original transferred allocation once.
All other retained immutable storage remains live until successful
release, to be freed by the kernel owner separately.

Only the host build has the private publication bridge
(`cfg(st2_host)`); the C host-only batch retirement function is
guarded by ST2_HOST. A kernel build has neither a publication/ACK
export nor a data submission function in the new ABI. Seven exact
native candidates (DIRTY, A1, B1, A2, older A1 preserving A2 ticks,
B2, CLEAN) are compared to the old full decoded Rust shadow and
the independent Python full expected-wire native oracle. All bytes
of both candidate groups and every unaffected wire group must
agree. The host checks both output and predecessor views and
released-buffer exact equality. This is a private memory-model
successor observation, NOT a checked device acknowledgement. Every
actual DATA, metadata completion, fence, exact physical readback,
mapping/block errseq, global mount failure and actual synchronized
drain check of the existing writer remains mandatory in a future
enabled runtime.

## Result and actual remaining gate

- Real positive full enrolled geometry: 10,925 allocated clusters,
  one exact canonical expected wire 616 × 4 KiB = 2,523,136 B,
  two real 4,096-page target origin maps and one real 2,048-page
  reserve origin. Full native enrollment/refusal tests; no extra
  mutable full cohort.
- Actual negative interleaved layout passes all pinned native and
  E2 enrollment facts, specifically refuses cross target FILE/
  other parent read LCN 23 before owner creation.
- Actual independently pinned noncanonical control unused bank and
  noncanonical enrollment identity with valid CRC are both refused.
  Wrong external seed/enrollment digests and aliased live/seed,
  changed actual control current, cross-cache adapter, unsafe
  observed alias and pending/borrow/cancel/release paths are
  refused with no write callback. Host preimage and full expected
  successor exact comparisons succeeded.
- Old/new actual 16 pure native tests each; actual root-only V1
  two epochs old/new Rust and independent Python exact. Seven
  actual positive V3 full expected-wire successors. Normal and
  overflow/debug-checked result documents exact. No device write
  or flush callback call occurred in any fixture.

The source is ready for the next **actual kernel integration/gate**,
not a new abstract journal model. The necessary next bounded patch
is a separate enrolled mode in the actual `rntfs_fill_super`
and Standard setup, an external privileged dual pin lookup with the
complete seed descriptors/actual current capture, strict original
QEMU-only device/external-writer qualification, actual per-target
inode/parser pin and dirty stamp/map selection through the existing
writeback path (not a caller-supplied arbitrary data home), one
shared borrowed workspace and existing locks. Only after matching
kernel/guest compilation and actual read-only admission tests
may the old checked native DATA completion and metadata pair/fence/
readback/errseq receipt be connected to a private expected
publication interface; it is deliberately absent here. Actual
two-pinned mapping drain before clean guard, physical fault
tests, complete independent raw/native RO/clean reopen and
one-target kernel regression must pass before any QEMU concurrent
throughput result. Pi host Rust is available, but a matching
kernel+QEMU environment is still missing. No main/default/runtime
change and no real-disk or recovery claim.

Stack qualification work and current limitations: [STACK.md](STACK.md).

## Report-only initial qualification

The internal `rntfs_st2_verify_ro` C ABI shares the exact preflight,
native lookup, independent enrollment pin, full native census and
physical role-exclusion checks with the existing owner path. It returns
only a scalar `st2_report` after exact comparison of every pinned native
metadata group against the live read-only source. It does not hand back
a `V2Registered`, initialize a slot, allocate a full live capture, build
a stamp/lease, issue a write/flush, or claim any future writable authority.
There is no new ioctl, mount option, device writer or ACK path.

All caller-owned pointers are bounded and non-overlapping as in the
original contract. The privileged C caller must hold mount lifetime and
the existing mount serializer. On a nonzero result the report must not
be consumed; the verifier writes it only after the comparison and final
context check. The staged C callback accepts only the project’s exact
synthetic virtio geometry with both RO mount and RO block device, and
uses the existing exact referenced buffer comparison. It does not
change the old RW capture predicate. It is not a test of concurrent
external writers or future media persistence.

Both optimized and checked host-native runs, using fresh synthetic
images, exercised a separate report-only caller before the old owner.
On the admitted 128 MiB fixture all nine scalar values including the
coordinate arrays matched the old report (1, 616, 10,925 plus six
coordinates), all 616 native groups were independently compared, and
no old RW capture callback was invoked by the report-only caller.
Both external pin mismatches, the disabled host RO context and the
existing rejected layouts were refused without a report publication.
The original 10,240 mapped-page and seven successor checks still passed.
The host context flag only models the physical RO check; the new C
callback is not yet reachable from the default VFS. The full guest
stack and entry-point proof remain separate requirements.
