# E2: reduce call frames before kernel qualification

This is a research-only follow-up to #106, not a change to the default
driver, the storage format, the writer or the recovery contract.

The caller-allocated binding workspace now owns the three immutable origin
tables. Each target proof is built directly into its private owner slot,
and partial initialization never publishes the slot. The mount-local
directory workspace owns two decoded targets, the bounded traversal stack
and visited set, and two alternating buffers for folded names. The seed
and current traversals run sequentially. Every new key is validated;
shorter names clear the reused tail for exact name comparisons. The
checked result returns only the target fields consumed by the successor.
The public FFI call now sequentially validates its arguments and pins,
reads the actual native control through the shared native parser, then qualifies
and publishes the inactive owner. Intermediate state is private to the
call. The experiments neither add a write hook nor turn on a runtime path.

## Individual compiler frames (bytes)

| Symbol | Clean #106 | Saved origin/proof changes | First workspace refactor |
|---|---:|---:|---:|
| `rntfs_st2_init` | 10,072 | 2,888 | 648 |
| `authority::validate_enrolled` | 11,624 | 2,200 | inlined |
| `authority::v2_target` | 1,320 | 1,320 | 632 |
| `parent::checked_scoped` | 4,200 | 4,200 | 824 |
| `parent::walk` | 3,816 | 3,816 | 536 |

Identical x86-64 userspace-target object compilation for all columns,
upstream rustc 1.100.1 (20ddd0171), LLVM 23.1.5, GNU binutils for
demangling. The middle column is the recovered uncommitted checkpoint,
not a separate release. These are compiler-reported single-function
frames, **not** a kernel build, whole-call bound, I/O timing, or speedup.
The split gives the final private phase its own 3,720-byte frame; calling
it does not coincide with independent native control lookup.

Run from the root of each checkout, using a distinct scratch directory:
```sh
python3 -B research/standard-two-target-enrollment/stage.py --out "$OUT"
RUSTC_BOOTSTRAP=1 rustc -Awarnings --edition 2021 --crate-name parser \
  --crate-type rlib -C opt-level=2 -C panic=abort -C no-redzone=yes \
  -C code-model=kernel -C relocation-model=static -C force-frame-pointers=yes \
  -C codegen-units=1 -C symbol-mangling-version=legacy -Z unstable-options \
  -Z emit-stack-sizes --emit=obj="$OUT/comparison.o" "$OUT/parser.rs"
python3 research/standard-two-target-enrollment/frames.py "$OUT/comparison.o"
```
The three sentinel limits fail on the baseline and pass on the new
object. A missing section/symbol is an inconclusive measurement, not a
pass. Compiler identity, options, source paths and object emission matter;
a Kbuild object is not interchangeable with these comparison objects.

## Host regression and qualification boundary

The normal #106 fixture runner, using the original and new Rust native
tests and the original C adapter/FFI entry, is the functional check.
Ordinary and interleaved synthetic images are not host-mounted. The
supported fixture checks 10,240 mapped pages against the independent
native origin and seven successor byte sets. No storage writes are issued.
The disk entry point in a guest is **not** qualified here. The generic
reader handles listed attributes and bounded directory depth; the driver
must account for the full chain, nested traversal, VFS and I/O callbacks
against the exact kernel thread budget, not just the largest frame. The
internal static subtotal alone still reaches 12,112 bytes on one path in
the comparison object. This is not a worst-case bound. Keep the guest
enrollment experiment and all subsequent write tests gated; no benchmark
or change to promised durability is claimed.

## Reuse the census bitmap instead of sorting a second plan

The pinned E2 profile covers exactly 32,768 positions. Once the independent
allocation census has succeeded, its 4 KiB scratch map is dead: clear and
reuse it for the metadata union. Insert boot group zero and each native
group exactly once. The advertised wire must remain strictly ordered,
contain the same number of groups, and contain only marked positions.
Those conditions prove set equality, including rejection of duplicates,
missing or extra groups. The target/reserve exclusions and 8,192-entry
cap are unchanged. This replaces a second table of 8,192 u64 values and
its sort, without relying on a checksum or touching the on-disk layout.

In the same x86-64 objects the actual C ABI size getter for the permanent
bind workspace changes from 120,568 to 55,032 bytes relative to the frame
refactor: exactly 65,536 fewer bytes per qualified binding, not 65,536
bytes of I/O saved. The public size-query contract is unchanged. The new
set test exhausts all 256 subsets of an eight-element universe covering
byte and volume boundaries, and checks exclusivity, order and exact count.

A separate cloud control booted the official Arch 7.3.8-arch1-1 kernel and
its **stock ntfs3**, not this driver, in QEMU 10.0.13 TCG. The guest checked
the block-device read-only flag, mounted a new synthetic 64 MiB image
read-only, read and compared a 29-byte payload, unmounted and powered off.
The host compared SHA-256 before/after. This validates the restored test
machine, not RoadNTFS kernel enrollment or its performance.

## Keep ordinary native lookup but bound the enrolled profile

The general native reader still handles listed attributes. The narrower
E2 census already disallows listed attributes on allocated files. The
E2 entry now instantiates the same native walker and FFI lookup with
that restriction; both the actual root and the resolved target are
checked as they are read. It does not substitute a caller-supplied
address or skip the on-disk read. The host regression independently
invokes the general C ABI lookup and compares its inode and every
returned file-information field to the E2 lookup. During E2 parent
proof construction, the seed and current targets are validated in the
existing scratch slots; the cold path borrows the current target rather
than retaining another full by-value copy.

With identical x86-64 comparison-object settings the partial static
direct-call subtotal falls from 12,112 to 9,488 bytes. This counts
direct machine-code edges but is **not a worst-case bound**: recursive
directory traversal, callbacks, C frames and kernel headroom remain
outside the calculation. The three individual sentinels remain 648,
824 and 536 bytes. Both optimized and checked host runs passed:
16 baseline tests, 17 current tests, 10,240 mapped pages, seven native
successors, unchanged image and zero write callbacks. Neither the
enrolled kernel module nor write paths are enabled by this result.

## Actual Linux Kbuild, matched compiler, individual frames

The baseline #106 and the staged sources at a14ffcc were both compiled
as `parser.o` with the signed Arch Linux 7.3.8-arch1-1 headers and the
same Arch-packaged rustc 1:1.100.1-1 (20ddd0171), LLVM 23.1.5. Upstream
rustc with the same version string is **not** compatible with the
distribution-built core metadata. This is a compilation test; no
experimental object was installed or loaded.

| Symbol | #106 Kbuild | #107 Kbuild |
|---|---:|---:|
| `rntfs_st2_init` | 10,104 | 632 |
| `parent::checked_scoped` | 4,184 | 824 |
| `parent::walk` | 3,784 | 520 |

Run from the root of each checkout with its own output directory,
matching kernel build tree and matching compiler:

```sh
python3 -B research/standard-two-target-enrollment/stage.py --out "$OUT"
RUSTC_BOOTSTRAP=1 make -C "$KDIR" M="$OUT" RUSTC="$RUSTC" \
  KRUSTFLAGS=-Zemit-stack-sizes parser.o
python3 /path/to/this-branch/research/standard-two-target-enrollment/frames.py "$OUT/parser.o"
```

The check handles normal Kbuild v0 symbols and the merged `.text`
layout by matching every stack-table RELA entry to an exact function
symbol in its own text section. No codegen switches are changed merely
to enable symbol lookup. Both the Kbuild and comparison-object
baselines fail the sentinel check (exit 1); both new objects pass
(exit 0). In all four outputs `whole_call_proven` remains false.

## Complete module link and remaining read-only boundary

The same cloud build also linked `rust_ntfs.ko` for 7.3.8-arch1-1,
including objtool, modpost, ORC, BTF and BTF.base. C used GCC 16.2.1
20260810, GNU binutils 2.47 and pahole 1.32 matching the distribution
build. The result was 10,701,096 bytes with debug information; size is
not resident memory use. Existing warnings remain. Neither the .ko nor
any experimental mount was loaded on a host or guest.

The native capture callback currently delegates to `direct_lab_rw`,
which explicitly requires **both** a writable mount and a writable block
device. An adjacent old comment saying the mount is physically read-only
does not describe that predicate. A true read-only E2 qualification must
not flip those checks, fake a writable device, use the host-only publication
bridge, or enable any write, receipt, ACK or recovery path. The default VFS
still has no E2 caller. The required next boundary is a separate **read-only
verification** operation with no writable owner hand-off: externally pinned
inputs, a read-only mount and block device, checked reads and scratch ownership,
a result report and release. A later writable enrollment continues to use all
original admission predicates and independently validates its state. Guest
qualification requires the complete C/Rust depth and kernel headroom review
first. Do not equate the stock control, passing host FFI, or a full module
link with a successful enrolled guest mount.

GCC's static frame records for the C bridge on this build report 56 bytes
for `rntfs_read_disk`, 40 for `rntfs_read_disk_bulk`, 88 for
`rntfs_direct_locked_read` and 8 for `rntfs_direct_sha`. These exclude
kernel callees such as the buffer cache and are not their transitive bound.

## Report-only direct stack budget and conventional I30 traversal

The report-only entry is now separate from owner initialization.
It calls the original shared validation and native lookup, compares
all external-pinned groups through a C callback which demands an
RO mount and RO block device, and returns a report only. The old
RW capture and its predicates are byte-identical. No staged VFS
caller or writable option is added.

The shared native mapping-pair decode now fills an already-owned
run array for I30 allocation and bitmap streams. The by-value API
delegates to that same routine; validation, range limits and mapping
pair rules remain identical. Native I30 traversal uses a single
loop and fixed nine-cursor array (root + eight children) instead
of nested node/child calls. A parent slot retains its original
block, offset, search state and resume marker. A separator is emitted
only after its selected child, and a terminal child ends its parent.
The old visited bitmap and exact child VCN/depth checks stay in place.
No additional child read or changed on-disk representation.

With matched 7.3.8-arch1-1 Kbuild, actual partial direct frame subtotal
for read-only qualification is 9,408 bytes before run-buffer changes,
6,936 with shared in-place decode, and **6,320** with the cursor.
Earlier figures include the old depth cap in the comparison; the
final machine-code direct graph is now acyclic (90 functions).
A dedicated check uses the exact normal merged .text and stack-size
relocations from `parser.o`, identifies direct calls and rejects
reachable recursion or unresolved control transfers. External calls
receive separate conservative *prefix* budgets; this is intentionally
not a proof of their own frames or of the complete kernel stack.

```sh
python3 research/standard-two-target-enrollment/ro_stack.py "$OUT/parser.o"
```

The cursor version passes this 8 KiB internal-only budget; the
earlier recursive report-only object fails as unqualified (exit 2).
The route reaches only named read-only bridge/core/memory boundaries;
the highest prefix for native read callbacks is 6,112 bytes, SHA is
4,176, the RO context/compare bridge is 2,176. The actual C bridge frame
is 40 bytes and the RO context is 16. The three original frame sentinels
remain 632, 824, 520. The complete staged module again links with
matching toolchain including ORC/BTF. These are compiler/structural
results, not latency measurements.

Both optimized and checked host-native runs pass all previous
fixtures and read-only reports (616 groups matched, 10,240 mapped
pages, seven candidate comparisons). A separately generated *ordinary*
multi-block directory contains 257 named native files. The unchanged
native listing tool is the oracle; the real C ABI readdir returns
exactly that ordered list, repeated 17-entry stop/resume calls
reconstruct it exactly, and lookup of all 257 names returns their
native IDs. SHA-256 is unchanged and no write callback is invoked.
This tests native cursor order/continuation beyond the single-leaf E2
profile; it does not exercise a runtime guest or persistence.

The final whole-call gate remains closed: the unconnected VFS caller,
its live kernel stack, the shared kernel buffer cache, SHA, scheduler
and block-layer callback paths are not bounded by the direct Rust
object. A true enrolled guest requires a complete caller/callee budget
or an architecture isolating those phases into a bounded-stack
read-only verifier. No experimental module was loaded and no storage
write or recovery benchmark is claimed.

## Split qualification into I/O and an isolated process

A generic Linux kernel's transitive buffer-cache, block-device,
scheduler and I/O stack is not established by the direct Rust
function graph. Increasing a local limit or claiming that the missing
kernel depth is zero would not establish a safe kernel entry. An
alternative initial report-only route now exists in `frozen_ro.rs`:

1. Parse the bounded canonical seed in ordinary userspace, verify
   both independent SHA-256 pins, and validate the metadata-group
   proposal as a strictly ordered, unique bounded set. The proposal
   specifies a read-only capture, not evidence of ownership.
2. On a freshly generated private regular image, coalesce consecutive
   physical groups into exact reads. The observed read-only snapshot
   contains only that group set. Reject size, file identity, ordering
   or observed source changes. The test runner excludes external
   writers and checks the full image hash before and after.
3. Close the source file. Start a verifier thread with an explicitly
   requested 1 MiB userspace stack. Invoke the actual staged Rust
   parser/open and `rntfs_st2_verify_ro` on a memory-only context.
   Reads cannot fall back to a file or device. A hole in the frozen
   physical set rejects the report. Exact SHA-256 digests are computed
   beforehand and are reusable only on exact byte-equal inputs; any
   other digest request refuses the report. Every original owner and
   native authority check is retained. The E2 owner FFI is omitted in
   this special executable, and generic write/flush bridges fail closed.
4. Return only scalar report fields and read counts. No kernel module
   or VFS mount, no owner or transfer of permission to write.

The coalesced reader is bounded by the existing 8,192-group and
32 MiB seed caps. Its range lookup uses the strict integer ordering:
if first and last group positions differ by precisely the cluster
distance, the entire range is present. The callback has no file
descriptor and cannot trigger a nested block-layer read. Native
root lookup, upcase, control and the complete native allocation
census still run on the actual observed bytes. The separately
provided seed is checked against those bytes, not substituted for
them. This is an initial synthetic-fixture verifier and not a
general tool for live mutable devices.

Both optimized and checked runs on fresh 128 MiB regular fixtures:
616 groups, exactly 2,523,136 bytes captured (1.88% of the image),
9 adjacent-extent read requests and 87 subsequent parser read
calls satisfied from memory, 616 exact group comparisons, zero
out-of-set reads, forbidden callbacks or unknown digest inputs.
All six physical coordinates and the group/allocated counts match
the independent native decoder. The role-conflicting layout and
wrong external seed pin are rejected. The prior 10,240 mapped-page,
seven successor and 257-entry ordinary directory tests remain
unchanged. All image hashes are unchanged; no disk writes.

This is not a kernel performance result: coalesced read requests
are not necessarily one operating-system syscall each, and a
requested userspace stack size is not a proved kernel stack budget.
The process design *does* remove the Rust qualification call frames
from the kernel I/O stack entirely by crossing the normal userspace
file-read boundary before the parser runs. It is not a substitute
for proving a future kernel/VFS qualification and writer caller.
A report is never authority for a later writable mount.

## Real stock-kernel QEMU round trip of the isolated process

The research guest executable is a distinct compile-time build
(`st2_snapshot` and `st2_qemu_guest`), not the ordinary regular-file
host executable. Only the guest build can open the sole designated
`/dev/vda`, with the initramfs marker, virtio-blk driver, actual
BLKROGET=1, 128 MiB capacity, 512-byte logical and 4096-byte physical
blocks checked before and after the capture. The default process
continues to reject every block device. The guest init verifies the
same block state, makes the device node read-only, and drops the
verifier child to UID/GID 65534. No experimental NTFS module is in
the initramfs. The only module loaded subsequently is the original
distribution ntfs3, for an independent read-only reopen.

Reproducible commands use already verified package artifacts:

```sh
python3 research/standard-two-target-enrollment/frozen_guest_fixture.py \
  --out "$FIXTURE" --tools "$TOOLS" --lib "$LIB" --include "$INCLUDE"
python3 research/standard-two-target-enrollment/frozen_guest.py \
  --out "$GUEST" --fixture "$FIXTURE" --kernel "$STOCK_KERNEL" \
  --ntfs3 "$STOCK_NTFS3_MODULE" --rustc "$RUSTC" --qemu "$QEMU" \
  --qemu-data "$QEMU_DATA" --bios "$BIOS" --busybox "$BUSYBOX_STATIC" \
  --cpio "$CPIO" --qemu-libs "$QEMU_LIB_DIR"
```

The runner accepts only a separately generated single regular
synthetic image, verifies its SHA-256 and seed against the manifest,
builds the report-only static guest process and checks that old E2
owner symbols are absent. It starts QEMU TCG with no network or VGA,
sets the only synthetic drive to `readonly=on`, and compares the
entire image hash after shutdown even if the guest test fails.

Observed twice (the direct harness and the final reproducible runner):
QEMU 10.0.13 TCG, official signed Arch Linux 7.3.8-arch1-1,
upstream Rust 1.100.1 (20ddd0171), static BusyBox from Debian.
All 616 groups, 9 capture extent requests, 87 frozen parser reads
and every scalar report field match the independent fixture decoder.
No out-of-set, forbidden or unknown SHA callback occurred. The stock
kernel's ntfs3 independently remounted read-only and compared the
first and last 4 KiB of both 16 MiB targets and the 8 MiB reserve
(24,576 bytes across three files). The SHA-256 of the entire synthetic
128 MiB image is identical before and after both boots. See
[frozen_guest_results.json](frozen_guest_results.json).

The expensive verification executes on a userspace stack; its Rust
frames cannot compose with the kernel's VFS/block I/O stack. Capture
uses only ordinary read-only userspace I/O, before the verifier thread,
and the kernel's code is unmodified. This establishes that separation
for the tested **process** architecture, not a transitive stack
bound for the inactive in-kernel E2 API. There is still no qualified
experimental VFS caller, writer, or real crash-recovery result.
A successful clean native reopen is not recovery of a dirty volume.

The final source was also rebuilt offline as a complete experimental
`rust_ntfs.ko` with the original exact Arch Kbuild, GCC, distro Rust,
objtool and BTF pipeline. Its three original frames remain
632/824/520 bytes and the report-only direct Rust subtotal remains
6,320. Neither this artifact nor any experimental kernel code was
loaded. Final optimized and checked real native host runs pass
16 + 17 tests, the 616-group frozen report, the original 10,240-page
and seven-successor checks, and 257-entry ordinary directory control.
