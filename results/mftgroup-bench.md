# Transaction-local MFT grouping experiment

Base: `53e9294`; grouped implementation `b916af2` + `16d579c`; malformed
sibling fixture commit `6166a67`. On 7.3.8-arch1-1 QEMU TCG, CPU 10–11,
all images synthetic regular files; never host module, mount or real disk.
Original prior build and modified build otherwise identical.

The 4 KiB scratch already allocated for ownership scans holds one raw logical
MFT group, preserving per-record USA/sequence/in-use and bitmap validation.
All logical sibling records are checked including unused records. Each group
is loaded once, from exact old journal overlay when present, not torn live
data. Distinct pre-existing zero-signature and sequence-error meanings are
preserved. Reference lookups use separate spare scratch for decode and fall
back for insufficient scratch or unsupported geometry; no persistent cache.

**Correctness:** 94 pure tests passed (2 preexisting ignored), full RO guest
PASS, 17 existing and 9 additional malformed initialized sibling cases
refused SHA-identically including journal, real interrupted and engineered
torn recovery exact. No additional panic relocations vs exact prior build.

**Namespace benchmark:** six paired triplets with order rotated, 128 MiB
native-prepared identical source, 170 file creates and 60-op phases, explicit
fsync+syncfs for both Rust builds and native as appropriate. All 18 results
verified by independent stock ntfs3 remount with 160 exact surviving files;
source unchanged. Times are median ms/op (lower is better), ranges/raw rounds
in `mftgroup-bench.txt`.

| Phase | Grouped | Baseline | Native ntfs3 | Grouped/base |
|---|---:|---:|---:|---:|
| Init mount | 63.128 | 69.068 | 26.542 | 0.914x |
| mkdir/rmdir | 18.802 | 16.878 | 3.451 | 1.114x |
| create | 35.895 | 26.641 | 6.225 | 1.347x |
| same-leaf rename | 21.018 | 28.510 | 3.825 | 0.737x |
| cross-leaf rename | 50.547 | 26.048 | 4.353 | 1.941x |
| resident leaf resize | 19.837 | 21.180 | 3.806 | 0.937x |
| unlink | 19.958 | 20.054 | 2.999 | 0.995x |

Wide I/O timing variation (including unchanged resident mkdir/rmdir phase,
stock mkdir/rmdir 3.3–40.8ms and baseline unlink 19–253ms); other workloads
on host SSD coexist. Paired geometric mean ratios remain mixed, so no overall
speed win, and potential write-path regression cannot be excluded. Stock
ntfs3 does not use this custom ownership audit/full undo durability protocol.

**Isolated clean-mount ownership audit:** 3 actual guests, each performs 12
paired mounts per cache regime in alternating driver order, module load and
postmount verification excluded from measurement. Same exact clean journal
seed cloned for both drivers; forced guest `drop_caches` only for cold regime;
non-dropped mounts labelled repeat, not guaranteed page-cache warm. Both
images independently native remounted and full SHA unchanged every round.

| 36 paired mounts per regime | Grouped median | Prior median | Grouped/base |
|---|---:|---:|---:|
| repeat | 55.398ms | 56.087ms | 0.988x |
| cold | 53.227ms | 53.854ms | 0.988x |

Conclusion: neutral measured isolated mount-audit performance despite fewer
block-buffer lookup calls. Correctness suite passed; do not claim a general
performance improvement or surpassing native ntfs3. Treat full reference
cache variant as optional pending narrower sequential-only evaluation.
