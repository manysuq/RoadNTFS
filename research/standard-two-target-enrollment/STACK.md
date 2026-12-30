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
reads the actual native control using the unchanged parser, then qualifies
and publishes the inactive owner. Intermediate state is private to the
call. The experiments neither add a write hook nor turn on a runtime path.

## Individual compiler frames (bytes)

| Symbol | Clean #106 | Saved origin/proof changes | This branch |
|---|---:|---:|---:|
| `rntfs_st2_init` | 10,072 | 2,888 | 648 |
| `authority::validate_enrolled` | 11,624 | 2,200 | 2,200 |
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
