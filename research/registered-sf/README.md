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
remain. The ordinary qualification uses the same RTL5
module, same byte-identical image clones, matched pwrite/fsync jobs,
independent native physical-image oracle and native stock read-only reopen.
Experimental registered preallocated target/reserve files only; one
target per mount, matched partial-EOF remainder, no arbitrary growth or
namespace mutation, fixed fallback up to 4 blocks, S up to 2048 available
reserve pages. Unclosed selected F remains unsupported. No real-device
or interrupted-operation claims.


## First five ordinary matched pairs

The new canonical module SHA256 042c9d92aedd89803f7e4e3f292c8e091e0a9af9dc39e3b7779f46e6333ab626.
A second clean stage checked all 46 input bytes against the built source
tree (tested-sources.json). These five matched pairs on two distinct
noncontiguous native target/reserve allocations produced ten exact
128 MiB postimages / 184 pwrite / 178 fsync, 40 Road mount cycles and
10 independent stock ntfs3 read-only reopens. Same exact RTL5 image
cloned for each mode, same pwrite offsets/bytes and fsync groups, same
complete route sequence and native logical DATA digests, exact native
SI according to each guest's actual observed timestamps. Each native
parser run count is independently predicted by the literal native
physical ownership map. No weakening of origin/bystander/bitmap audit
or ordering; bytes and flush counts agree in each pair.

The whole future proof now scales with relative/origin pieces rather
than individual target clusters. Nanosecond timing around just the
proof excludes its own reporting printk, while common admission time
includes checkpoint reconstruction/check, future native parser creation,
proof and the unchanged complete origin audit. Full fsync sums are
guest monotonic clocks, not device latency; scoped paired observations,
not a statistically qualified performance ranking.

| case | coordinate lookups old→affine | proof ms old→affine | common native admission ms old→affine | sum fsync ms old→affine | written KiB / flush both |
|---|---:|---:|---:|---:|---:|
| 0-mixed | 12352→32 | 2.63→0.54 | 9.65→7.60 | 94.53→67.40 | 472 / 51 |
| 0-pressure | 53976→876 | 20.90→1.35 | 59.54→31.29 | 277.59→259.98 | 1676 / 139 |
| 1-mixed | 32848→32 | 3.31→0.61 | 10.02→8.69 | 121.02→71.72 | 476 / 51 |
| 1-pressure | 141068→868 | 52.60→1.12 | 84.23→36.13 | 296.21→231.08 | 1676 / 137 |
| 1-staged | 32848→32 | 3.43→0.51 | 9.62→7.06 | 66.50→61.99 | 476 / 51 |

For the 4099-page pressure workload, 141068→868 coordinate lookups
and 52.60→1.12 ms direct proof. Common admission 84.23→36.13 ms;
the unchanged live origin census now dominates this timed section.
The total fsync sum 296.21→231.08 ms is one pair, further repeat underway.
An attempted 8192-page fixture was rejected by the existing independent
native allocation builder (it did not meet the mandatory three-/two-run
fragmentation shape); no module was mounted on it. Remaining tests use
the known prior 4099/2048-page matched-tail native profile; neither
arbitrary new geometry nor 8192-page live qualification is claimed.


## Wide and dual proof qualification

Two more full matched pairs on the prior 4099/2048 native allocation with
2049-byte terminal EOF, including an actual 2047-page S transaction and
F4 overwrites before/after S; also a 34-window map capacity pressure case.
Two further independent volumes exercise *both* whole proofs in every
admission, with complete native run counts independently modeled and exact
postimages checked. This gives direct simultaneous per-page/affine
equivalence witnesses at native fragmentation, partial EOF, F fallback,
and large S. All six full images and stock read-only reopens pass.

| case | coordinate lookups old→affine | proof ms old→affine | admission ms old→affine | fsync ms old→affine | written KiB / flush both |
|---|---:|---:|---:|---:|---:|
| 2-wide | 32848→32 | 2.69→0.56 | 9.73→7.11 | 121.65→117.86 | 8640 / 51 |
| 2-pressure | 141068→868 | 47.80→1.37 | 76.37→29.96 | 254.72→202.40 | 1664 / 137 |

Total covered so far: 7 complete matched pairs plus 2 dual-witness volumes,
16 exact synthetic 128 MiB postimages, 310 normal pwrite / 301 fsync,
64 Road mount cycles and 16 stock read-only reopens. All matched proof
and common admission sums improved; seven matched fsync sums also lower
in the single paired observations, but warm full readback intervals vary.
The allocation census now dominates the traced common preflight in
pressure cases; next meaningful work is reducing repeated native MFT
census reads through a whole-block bounded scan without dropping any
current owner/bitmap validation. No broader durability claim.


## Repeat and default-mode regression

Five retained prior S-only ordinary native volumes on the canonical
module's actual default admission_mode=1 and tracing *off*, including
the prior real 2047-page partial EOF S window. All exact full images,
visible native SI and stock read-only reopens matched. No staged source
generation or policy-specific module build. A repeated 4099/83-page
pressure pair in opposite run order verifies 141068→868 coordinate
lookups again with exact paired DATA/FILE/control/bitmap state and
identical write/flush counters. Its direct proof 43.53→1.09 ms,
common admission 74.71→32.06 ms, fsync sum 262.74→213.56 ms.
Original paired pressure fsync 296.21→231.08 ms. Both observed
fsync sums are lower (approximately 18.7–22.0% lower in these two
controlled pairs), while full warm DATA readback interval varies, so
do not generalize to production write benchmarks. The exact work
reduction is independent of TCG timing variability; the unchanged
owner census/audit is now the larger admission component.

Total: 8 ordinary matched pairs, 2 dual-witness volumes and 5 default-mode
S-only regressions, **23 exact 128 MiB postimages, 418 normal pwrite /
399 fsync, 92 ordinary Road mount cycles and 23 stock ntfs3 read-only
reopens**. Native run proof remains complete, allocation census remains
live. No wire-format change, no accelerated ordering or new deployment,
growth, arbitrary file/multi-owner or interrupted-operation claims.
