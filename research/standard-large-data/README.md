# Representative sequential fixed DATA — 16 MiB, actual bounded batches

Start draft #107 `5de6aabb3179cedbf2892e68de4b8978219d902a`. No new writer
source in this stage. Compare exact previous joint-best Standard
baseline (full live warm census), previously verified conditional NORMAL
fast with the new opt-in cold capture, and stock native ntfs3 as context.
Separately profile the same large workload using the previous warm
diagnostic .ko. Ordinary fast assumes no external raw/metadata writer;
no strict/recovery/power-cut/general-writer claim, no real device or E2.
Stock modifies native metadata/timestamps, app-level fsync boundaries
matched but not the same complete durability/metadata contract.

## Exact builds and workload

Independent Pi/cloud exact baseline 52-file source projection manifest
`43a66b251ddaf52f0142d183ede295f54314863f9453761735c07d5b5cd38772`
matches the previously checked joint-best baseline. Signed isolated
Kbuild MODPOST/link/BTF PASS (same inherited objtool warning). Module
SHA-256 `fdfe6f9469c6f67eab3bbce5833f487bc02608d30a7a45da5e9d08db2920d698`.
Previously verified 57-file fast cold stage manifest
`f3de02b6ce692189a08c9ba9609e780d906776d42c1fcad8a149e47caf859208`,
module SHA-256 `2b59b44aa6b88e5fb04808d6e7c514e91f09be0c4ad0b857adf02248241ec675`.
Neither warm telemetry nor quiet trace flag used in clean speed arms.
Diagnostic warm-stage .ko SHA
`2975c3a8c2b610781f2450de78b758f6ab74c52ee1cd130b2c083aa23b201f44`
only in separate large diagnosis, never mixed in clean comparisons.
Same signed 151-package Linux 7.3.8-arch1-1 / Rust 1.100.1 / GCC16.2.1 /
QEMU11.1.4 TCG lab proof
`999d592fe59d07c6d216123f98f08e9c40089aad93471decf428aa502d340b55`.
Existing exact prior comparison harness is pinned by SHA and narrow
source substitutions. New workload uses original app executable's
large sequential branch: 128×128KiB aligned pwrite × 128 calls, exactly
16MiB existing fully allocated target DATA, fstat each, identical
entropy input and ordinary close/drain. g8 = app fsync every 1MiB
(16 application acknowledgements); g128 = app fsync at whole file
(one app acknowledgement). The bounded 2048-page internal batch limit
still applies; no removal of a checked fence. Guest reads the existing
ordinary per-successful-batch klog ring records only AFTER the measured
drain to verify actual page/member/batch counts; quiet flag off. Guest
sets console printk level 3, not per-batch serial output.

Every Road row uses previously independently verified exact whole-image
expected DATA oracle from original native FILE independent mapping
pairs, actual checked device flush count, target/reserve/bitmap/native
allocation and LogFile validation, stock native readonly actual bytes,
fresh Road reopen exact. Stock readback/native oracle contextual
not whole-image equality (stock legitimately updates metadata).
Measurement warm ns includes pwrite, fstat, fsync, ordinary close/drain
after mount; mount/open and cold separately; throughput is 16MiB /
warm elapsed, not physical disk bandwidth or general filesystem score.
Process CPU is guest CLOCK_PROCESS_CPUTIME_ID (includes syscall kernel
work, not hardware host cycles), diskstats aggregate service time
is not itself latency critical path. No cross-host timing comparison.

## Actual smoke and clean matched evidence

6/6 smoke actual (three arms each g8/g128 on sparse fixture): all
independent oracles and exact bounded counts. 36/36 final clean
matched rows (three cyclic order rotations per density/group):
24/24 whole-image expected Road, 24/24 ordinary fresh Road reopen,
36/36 native target/reserve/bitmap and stock native readonly. On **every**
Road g8 row 16 internal ×256 pages / 8 members; g128 two internal
×2048 pages / 64 members for one app fsync. In all Road rows 4096
submitted pages, 32,768 device write sectors exactly. Total 216 actual
Road checked device flushes and publications across 24 rows; app-level
acknowledgements 204 (bounded g128 split adds 12 internal fences).
24×4096 independently validated user DATA pages, no skipped page.
Fast 12 initial maps, 12 first warm full census calls and 96 omitted
repeat warm census under prior conditional normal contract; all 108
Fast checked flush/ACK, zero pending/mismatch/error. Actual count
separately preserved for stock contextual.
The heavier workload exposes a substantial discrepancy missed by
the former 1MiB revisiting microbenchmark. Do not select favorable
single trials or ignore large outliers; all matched rows retained.


### Clean matched medians (ms, MiB/s)

| cohort | baseline warm | fast warm | stock warm | baseline MiB/s | fast MiB/s | stock MiB/s |
|---|---:|---:|---:|---:|---:|---:|
| sparse g8 | 279.216 | 273.843 | 141.014 | 57.30 | 58.43 | 113.46 |
| dense g8 | 255.547 | 307.205 | 153.325 | 62.61 | 52.08 | 104.35 |
| sparse g128 | 251.752 | 825.665 | 108.477 | 63.55 | 19.38 | 147.50 |
| dense g128 | 520.731 | 710.443 | 119.587 | 30.73 | 22.52 | 133.79 |

| cohort | baseline/fast/stock mount/open ms | baseline/fast/stock guest process CPU warm ms |
|---|---:|---:|
| sparse g8 | 80.422 / 73.307 / 44.153 | 244.132 / 240.210 / 98.376 |
| dense g8 | 153.445 / 86.998 / 37.953 | 226.087 / 258.215 / 110.403 |
| sparse g128 | 68.303 / 78.866 / 35.204 | 233.114 / 797.909 / 94.181 |
| dense g128 | 158.499 / 85.350 / 39.831 | 504.338 / 692.711 / 103.440 |

Stock has 17 actual checked flush requests in every g8 stock row,
two in every g128 stock row (114 total). App fsync boundaries equal;
g128 gap **cannot** be explained by extra Road flush count. Native
fast still has substantial verified dense cold-mount benefit but
large warm DATA is **not** close to stock on this host/workload.

All warm pairs (ms), baseline / fast / stock, no outliers removed:

| cohort | trial 1 | trial 2 | trial 3 |
|---|---:|---:|---:|
| sparse g8 | 298.972 / 373.051 / 191.033 | 266.226 / 273.843 / 141.014 | 279.216 / 256.510 / 130.539 |
| dense g8 | 293.109 / 448.815 / 153.325 | 255.547 / 256.285 / 130.800 | 233.430 / 307.205 / 334.856 |
| sparse g128 | 251.752 / 385.877 / 109.093 | 926.561 / 825.665 / 106.218 | 214.511 / 844.818 / 108.477 |
| dense g128 | 681.783 / 710.443 / 119.587 | 248.135 / 783.138 / 125.478 | 520.731 / 233.337 / 108.892 |

Sparse g8 process CPU ~240ms fast vs 98ms stock; dense g128 ~693ms
fast vs 103ms stock. Baseline also has pathologically long g128
observations; gap is not evidence that fast map gate itself is
quadratic. These virtualized process-clock costs still do not identify
hardware native cycles. Need isolate precise phase.

## Separate larger-workload depth profile

8/8 actual large diagnostic rows, same exact native/raw/RO/reopen and
batch oracles as clean workload, same 72 checked actual flushes/ACK
(4×16 g8 + 4×2 g128), 8 first warm full censuses and 64 omitted repeat
censuses. No changed persistence semantics. Do not mix these
instrumented times into clean comparison.

All measured large profile rows (ms), no selection:

| cohort trial | warm | guest CPU | generic pwrite | map | bdev buffer refs | cache copy | BIO submit | wait | checked fence |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| sparse g8 1 | 313.731 | 264.025 | 128.206 | 2.283 | 45.163 | 30.863 | 5.746 | 18.504 | 18.799 |
| sparse g8 2 | 236.295 | 209.803 | 63.595 | 1.835 | 74.119 | 24.424 | 3.231 | 10.947 | 9.385 |
| dense g8 1 | 261.129 | 230.415 | 66.211 | 2.260 | 84.084 | 26.649 | 4.026 | 14.029 | 11.899 |
| dense g8 2 | 285.711 | 246.740 | 114.408 | 2.056 | 41.800 | 26.433 | 4.097 | 17.297 | 13.543 |
| sparse g128 1 | 241.991 | 225.520 | 103.575 | 2.666 | 42.979 | 30.110 | 7.638 | 3.840 | 4.020 |
| sparse g128 2 | 808.189 | 787.004 | 107.092 | 2.390 | 38.069 | **604.928** | 3.134 | 3.454 | 3.635 |
| dense g128 1 | 897.978 | 867.453 | 123.671 | 3.178 | 43.464 | **662.392** | 5.693 | 4.493 | 4.569 |
| dense g128 2 | 243.672 | 226.208 | 108.332 | 2.214 | 38.464 | 26.178 | 2.699 | 4.386 | 4.589 |

Source-level copy phase is the old loop taking the borrowed locked
writeback source folio, mapping the pinned bdev destination folio,
clearing its uptodate bit, copying each page, unmapping and
coherency preparation; inclusive timing, does not yet isolate the
memcpy instruction from kmap or cache preparation. Large 16MiB
reference acquisition and copy are major overhead even on normal
runs, and catastrophic copy phase **repeated independently in both
densities at 2048-page batch size**. This immediately rules out
first-map/FFI cleanup or fence omission as the answer. Preserve all
checked fences; the device wait phase is tiny in the bad g128 runs.

## Evidence and concrete next direction

Complete [results.json](results.json), 160,597 bytes, SHA-256
`387b292d9d9f504d6819c83f3542e61a9d1f05060a8d360933ed332171a227e6`.
Raw evidence checkpoint `RoadNTFS-107-large-data-evidence.tar.zst`
(151,160 bytes), SHA-256
`833c48c822196bfca09829b55dc81406f60570c4d8b19af3380ed4f2985dda85`,
complete raw logs, actual source manifests, signed proof and baseline
Kbuild. No new writer or default promoted by this stage.

Next investigate a narrow direct borrowed-file-folio BIO fast sink
rather than passing DATA through a second bdev pagecache copy. It
requires separate source-level cache coherence and locking proof:
same proven logical/physical identities and full independent per-page
map, no dirty/cache data silently dropped, no direct route if target
native cache is resident or lock/topology is not proven. Preserve
existing coherent sink as fallback **only before any submission**,
hold stable source folio WB ref through all completions and the original
checked fence, actual errors latch and no fallback/ACK after failed
submission. Require checked cache absence pre/post with correct lock
order and whole synthetic bdev geometry, validate read/refault
coherence and deliberate pre-populated raw cache fallback, exact
native/whole-image readback, fault EIO before/after qualification.
Consult [Linux 7.3.8 block device read/write path](https://github.com/gregkh/linux/blob/v7.3.8/block/fops.c)
and [pagecache range / mapping synchronization](https://github.com/gregkh/linux/blob/v7.3.8/mm/filemap.c)
for kernel locking. No guarantee about real volumes/aliases/strict
terminal ownership, no default, only qualify in isolated synthetic
VM after proof; if ambiguous reject rather than skip a check.
