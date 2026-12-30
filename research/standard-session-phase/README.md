# Diagnostic-only Standard baseline vs conditional NORMAL fast phases

Start `8cb23865ac906d7e29bde37dbed5ec235366f008` (#107). The production
sources and previous independently tested exact/fast stages are unchanged.
Synthetic regular-file QEMU only, not a real-volume or power-cut test.
Fast retains its explicit ordinary filesystem assumption (no external raw
or metadata writers); not strict/mediated, not the default and not a
general writer or recovery implementation.

## Exact diagnostic construction

`stage.py` regenerates both independently already-tested source manifests
before inserting only timing/counter instrumentation: 3 C files on the
exact baseline, 4 on fast. The exact Rust source is unchanged. No counter
is used by authority, map comparison, validation, I/O, fence, failure,
locking, or acknowledgement decisions. Existing branch checks and early
returns stay in place. No per-page printk; four summaries on ordinary
shutdown. Clock calibration takes 4096 pairs before measured mount only.
`compare.py` derives the exact prior harness by SHA-256 with narrow checked
substitutions; all ordinary entry-point and whole-image/native/reopen
oracles remain. `collect.py` separately requires complete matched rows,
correct order, seed/guest identity, actual flush and scan counts.

Independent stage manifests regenerated on Pi, cloud byte-equal:
- Baseline 52 files, manifest SHA-256
  `e79a794bfd2a940bde4541abe28c799944e69df60395608a02f31e190cb390ee`.
- Conditional fast 55 files, manifest SHA-256
  `ce0fed28b889d1443f4cbb4f51be9919a28ed1784b998604aa07b052fd49863a`.

30 Dec 2026: new lab, not a continuation of old timing host/cache.
Pi source bundle 500,275 bytes verified SHA-256
`af37c528fa9032820786b3a74e1afb3d61afec2924d95188a5efb646226aff74`.
Exact 170 tracked runtime subset files + 2 diagnostic scripts, 172 file
SHA manifest `4e902576f726f292c477dfee7fda55ae0ece412568d6b9c606b066ea349d46bd`.
151 pinned signed
packages (630,305,412 bytes), plus signing keyring, independently SHA-256
and PGP signer/primary checked before extraction from official archive.
Verification reference SHA `c97074eb654d21c1a7fe4f6e7d623a482f043ff1e50d123e44d7bd170ed83a62`
(actual signature evidence in raw archive).
Kernel 7.3.8-arch1-1, Rust 1.100.1, GCC 16.2.1, QEMU 11.1.4 TCG,
native ntfsprogs 2026.11.30. Both Kbuild MODPOST/link/BTF succeeded.
Same warning types/counts (inherited Rust objtool diagnostic remains;
no frame-size warning, not full stack-bound proof). Tested module SHA:
- baseline `006ba3e7f29ce489b0e21f845172ba3837190d345148278d14c9c7fd934d3b07`
- fast `e5ad99a5ed8425d12d501d02da14ae6048325bef11a380dc84751dac3b68f37f`

## Matched measurement, not a new speed claim

Same 64 x 16 KiB revisiting aligned pwrite workload, fstat each, ordinary
fsync every 1 or 4 pwrite calls and close/drain, identical fresh 128 MiB
regular-image native seed per pair. Two trials each density/group, exact
opposite order; dense starts fast, sparse baseline. 16/16 matched rows
+ 2/2 smoke pass. Each exact whole raw image, independent native
target/reserve/bitmap and stock native readonly validation, fresh Road
reopen exact. 640 checked actual data flushes/ACK in main rows (320 each
arm), fast 8 initial full native maps (32,768 independent pages), 8
first warm full censuses and 312 of 320 omitted repeat censuses.
Both observe every required physical page and retain live home/control,
every exact member plan and checked completion/fence. No stale certificate,
no pending state on reopen. Smoke adds 128 flushes, 63 omitted repeat
censuses. Stock is independent native RO here, **not a timed write arm**.
Previous uninstrumented four-arm 64-run matrix is speed evidence; these
new timings diagnose hotspots and host variability, not production
performance. No comparison across different hosts or calibrated subtraction.

### Pairwise (baseline → fast; milliseconds)

| cohort | trial 1 warm | trial 2 warm | trial 1 mount/open | trial 2 mount/open |
|---|---:|---:|---:|---:|
| sparse g1 | 100.910 → 138.683 | 95.108 → 86.633 | 74.667 → 89.027 | 67.595 → 72.036 |
| dense g1 | 178.449 → 89.848 | 137.946 → 152.604 | 160.168 → 142.326 | 158.253 → 184.937 |
| sparse g4 | 66.382 → 52.593 | 52.268 → 61.604 | 111.212 → 74.699 | 71.506 → 89.469 |
| dense g4 | 65.511 → 52.747 | 54.917 → 54.517 | 151.495 → 141.527 | 143.561 → 146.388 |

Fast wins 5/8 warm pairs, not all. Large I/O/host jitter; g1 dense trial
2 regress despite fewer scans. Two samples per cohort are deliberately
diagnostic, not precision throughput benchmarking.

### Inclusive median phase times (ms)

Mount/open: elapsed from app including original mount; nested within
fill, Standard admission; nested within admission are log/control/census.
Do not add child spans to parent.

| cohort, mode | mount/open | Standard | empty log | control initial | census initial | CPU mount |
|---|---:|---:|---:|---:|---:|---:|
| sparse g1 base | 71.131 | 41.794 | 19.599 | 9.606 | 9.511 | 42.508 |
| sparse g1 fast | 80.531 | 47.459 | 24.806 | 9.590 | 9.998 | 48.093 |
| dense g1 base | 159.210 | 127.263 | 24.721 | 9.166 | 90.341 | 66.373 |
| dense g1 fast | 163.631 | 131.437 | 18.747 | 10.335 | 98.902 | 65.823 |
| sparse g4 base | 91.359 | 60.589 | 28.855 | 15.440 | 12.999 | 50.973 |
| sparse g4 fast | 82.084 | 51.601 | 26.453 | 9.977 | 11.081 | 47.246 |
| dense g4 base | 147.528 | 116.228 | 21.617 | 9.779 | 81.768 | 64.312 |
| dense g4 fast | 143.957 | 113.289 | 19.347 | 8.795 | 82.229 | 60.324 |

Full warm publication totals exclude app pwrite overhead. Submit includes
setup/copy, I/O completion and nested sink identity; fence is ordinary
checked blkdev flush. Gate includes first-map and other nested identity
checks. The detailed row JSON retains separate pwrite/fsync/drain/CPU and
block counters and all individual intervals.

| cohort, mode | warm app | publish | census | home+control | gate | submit | fence |
|---|---:|---:|---:|---:|---:|---:|---:|
| sparse g1 base | 98.009 | 72.713 | 7.429 | 8.709 | 0 | 29.220 | 26.998 |
| sparse g1 fast | 112.658 | 82.940 | 0.817 | 9.505 | 4.442 | 38.463 | 29.076 |
| dense g1 base | 158.197 | 131.910 | 50.992 | 9.236 | 0 | 39.779 | 31.473 |
| dense g1 fast | 121.226 | 91.710 | 1.617 | 9.753 | 5.703 | 39.695 | 34.208 |
| sparse g4 base | 59.325 | 37.047 | 2.827 | 2.940 | 0 | 17.304 | 13.694 |
| sparse g4 fast | 57.098 | 33.148 | 0.719 | 2.744 | 4.234 | 16.423 | 8.614 |
| dense g4 base | 60.214 | 37.672 | 12.914 | 2.542 | 0 | 14.255 | 7.688 |
| dense g4 fast | 53.632 | 30.227 | 1.512 | 2.934 | 3.589 | 13.475 | 8.209 |

Cold app median baseline/fast respectively: sparse g1 169.140/193.189,
dense g1 317.408/284.857, sparse g4 150.684/139.182, dense g4
207.742/197.590 ms. `home+control` is sum of individual phase medians,
not a confidence bound.

Fast first entire independent map 1.819–2.715 ms in main rows (2.828
smoke), 4096 C native resolutions and 4096 Rust cached-piece FFI calls
per map. Nested FFI 0.794–1.162 ms, native 0.232–0.358 ms; other
per-write FFI 0.078–0.143 (256 batch calls/run), typed FFI
0.319–0.911 (80 or 128 calls), identity incl. nested admission/bound
0.541–1.434 ms over the whole run. Calibration: per-run mean clock pair delta 23.4–62.4 ns, wall per pair
56–117 ns; 8192 fine-grained map timer pairs per run introduce
nontrivial observer overhead. Do not subtract or claim precise CPU-only
FFI cost; all timers are inclusive. No first-map or identity-dominant
sample. A perfect removal of the entire measured first map would
save at most its measured ~2–3ms, and removing validation is prohibited.

## Negative ordinary I/O controls

Re-ran the previously verified `standard-session-fast/fault_fast.py`
against this exact **instrumented fast** .ko after timing runs.
**10/10** pass: sparse/dense actual completion/write and checked flush
EIO before first publish and after one successfully qualified publication;
targeted actual read EIO after qualification. Failed batches add no
ACK; repeat fsync/pwrite latch EIO, partial writes only allowed intended
user DATA, independent native raw allocation/bitmap/target/reserve and
stock RO verification. No power-loss simulation or recovery assertion.

Retained complete diagnostic rows and fault rows in [results.json](results.json)
SHA-256 `0a73d22d91537dffd995e1059fda9f7452e69363f51bb4b0fec25023cca23c31`.
Raw evidence checkpoint archive `RoadNTFS-107-phase-evidence.tar.zst`
(100,011 bytes), SHA-256
`6a59eb0550acb7963253d6e0f6bac940ba7e6390d2e67cfcaf7f5b95e06ba3c6`,
contains complete stdout logs, both build logs, source manifests,
exact signed package proof, result rows and diagnostic stage scripts.
Raw archive is retained separately from Git; no kernel binaries or
image fixtures in this commit.

## Decision and next bounded candidate (not executed)

Do not pursue an extent-only first-map rewrite yet: small inclusive
span; partial gains would be smaller and new proof complexity significant.
Warm fast submit+checked fence dominates all four cohorts (21.685–73.903
ms combined medians), includes physical I/O. No permission to drop flush,
report early ACK, or use stale ownership. Dense full cold census is the
dominant actionable phase: 81.8–98.9 ms median, about 55–60% mount/open,
276 native MFT groups (1101 records) vs 20 groups (77 records).
Sparse cold empty native log is larger (19.6–28.9ms) but already batched
32 pages. Do not repeat the rejected warm grouped MFT comparator.

Concrete next architecture: isolate cold `capture_mft` from bitmap,
`typed_audit` decoding and schedule construction. Current
`capture_mft` resolves every logical group using `census_group` and
serially reads each nonprotected physical group into its exact raw
record range; 276 groups need not have sequential waits. If fine-grain
measurement confirms cold read latency, construct a **bounded temporary
read wave** of at most 32 nonprotected groups resolved independently by
the same existing exact native resolver. Ensure no partial-tail buffer
overread, nonoverlapping exact logical destinations, device identity,
block geometry, range, arithmetic and all source checks; keep protected
home/guard copies from the existing trusted separate source. Pin every
buffer, read batch, wait every completion including failures, lock and
copy exact bytes to the same full raw snapshot. Run independent original
scalar capture as shadow, byte-compare the complete raw MFT, and still
perform full bitmap/owner/decode proof before any certificate. On I/O
error, unexpected alias/source/partial or mismatched bytes fail closed,
never authorize from a partly filled snapshot. Use heap-bounded
workspace rather than adding nested stack arrays; exact baseline
remains available. Only after matching shadow, no-write admission and
negative/injected I/O controls, then fresh cold+warm paired measurements.
No change to the existing writer in this diagnostic stage. Source does
not yet discriminate cold capture waiting time from decode time, so
do not assert the proposed transport is already faster or implement an
unmeasured broad optimization in this single profiling checkpoint.
