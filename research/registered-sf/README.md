# Canonical registered S/F4 kernel research assembly

This branch stops the chain of source-rewriting research generators for
the qualified RTL5 module from #57. The versioned RTL5 registration and
H/D/C wire format, shared one-target S/F4 buffered path and native SI/file
proofs remain the same. No change to root driver/main or other prototypes.

## Source build provenance

The immutable initialization commit e292ec6fae8a60f2800d6662805414fa4181a9c3
materializes the fourteen changed or new C/Rust sources from the exact
#57 generated source at 92a8ee6f8cea896a223a720f76c721189d06bcf2.
The other files are reused directly from the repository root.
sources.json lists the complete source input set and the SHA256 of each
baseline file. stage.py simply copies these explicit files unchanged
to a fresh directory; no substitutions, editing, downloads, compilation
or host module loading. On that initialization commit, --verify-reference
asserts *every* byte matches old #57. The reference and staged trees passed
diff -qr. Built against the same distro Arch Linux 7.3.8 / Rust 1.100.1
toolchain at the same Kbuild module path, the direct source build reproduced
#57's exact module SHA256 c120398ddaefd1580974c9d0cc3be76807eca9083272ada8824abe38c5e16ad9.
A different staging directory produced a different binary SHA (path-sensitive
build metadata); this is not failure of source reproducibility.

For subsequent commits, edit the actual files under kernel/, then:
python3 research/registered-sf/stage.py --out /fresh/private/build
make -C "$RK_SWAP_MODULES/build" M=/fresh/private/build RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" modules
The optional --verify-reference is specifically for the untouched first
commit, not for revised source. The prior research generators/test fixtures
remain available to reproduce older measurements; new builds require none
of those generators. Never load these experimental modules on the host.

## Common native admission: exact affine rather than per-page proof

The previous #57 C proof walked every logical target cluster and repeatedly
resolved both relative owner selection and original native fragmentation.
The target can be up to 8192 pages and a native logical run spans many
pages. That work need not be proportional to target byte length.

rphys_piece derives the maximal affine piece from the exact validated relative
owner-code interval, its original stream boundary, and native origin run.
It checks its complete bounds. prove_affine walks those pieces in VCN order,
coalesces precisely adjacent disk addresses, compares each maximal run's
start and *complete allocated length* against the independently decoded
future cached native FILE parser, proves complete coverage of the target
and retains the 32 native run bound. Never sample pages or trust an
unchecked native run. The older exhaustive per-page C proof remains an
ordinary comparison witness; the single module supports admission_mode=0
(legacy), 1 (affine default), 2 (both, compare complete run counts).
The full native origin/bystander/bitmap census is still performed live
and the native current checkpoint is still reconstructed and verified.
No mount-lifetime certificate or weakened ownership assumptions introduced.
Both S and F go through the same native_future_admit function after choosing
their validated future mask; native-capacity fallback rules remain exactly
as before. No change to DATA writes, WAL, fences, checkpoint levels, native
SI, logical EOF or control file. admission_trace records proof lookups,
proof-only nanoseconds, and full common post-builder admission phases.

A successful native parser run equivalence is based on coverage by the
exact same piecewise affine relative+origin composition, not on independent
sampling. All original live MFT bitmap/volume bitmap/bystander records,
both current and future owner FILE reconstruction and target SI checks
remain. The normal qualification is being performed with the same RTL5
module, same byte-identical image clones, matched pwrite/fsync jobs,
independent native physical-image oracle and native stock read-only reopen.
Experimental registered preallocated target/reserve files only; one
target per mount, matched partial-EOF remainder, no arbitrary growth or
namespace mutation, fixed fallback up to 4 blocks, S up to 2048 available
reserve pages. Unclosed selected F remains unsupported. No real-device
or interrupted-operation claims.
