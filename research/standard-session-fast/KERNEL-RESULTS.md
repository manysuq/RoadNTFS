# Actual conditional NORMAL fast Kbuild + matched 64-run matrix

Source starting commit `82bd7bafaace8510afa005cfc2728108f1f8d039`.
Separate opt-in, synthetic stage only; see [README](README.md).
No real devices, no E2/Witness/strict, no production/default change or main
merge, no general metadata or recovery capability. Ordinary-FS no outside
raw/metadata writer assumption is **not** strict mediated enforcement.

## Exact signed lab and builds

30 Dec 2026: independently verified 151 pinned Arch artifacts
(630,305,412 bytes), plus the pinned signing keyring, using exact SHA-256,
PGP signing subkey and primary fingerprints, successful detached signature
status, before non-root isolated extraction. Public source archive matched
all 1,296 tracked Git paths/modes/blobs in Pi's source tree (sorted tree SHA
`510357ee26fbe0de3f123d45ac23f38a70d8af8f6ddac33566e2475329bccd57`).
Kernel **7.3.8-arch1-1**, QEMU **11.1.4** TCG, GCC **16.2.1**,
Rust **1.100.1**, pahole **1.32**, native ntfsprogs **2026.11.30**.
See [actual signature evidence](browser-verified-full.json).
All three modules actually Kbuilt (MODPOST, link, BTF, exact vermagic):

| independent stage | SHA-256 of tested .ko |
|---|---|
| exact joint-best baseline | `74eb5a245442568adf4af1195e55dc3a700658b7aaea5e8a14496b4e92f62322` |
| exact live shadow | `e12a2d50766d56af442719274def93ed8d63e3bc329e1257a65b3abdd8513e4b` |
| separate conditional fast | `552c05be320f453b997b6e3c5bf0cb365098e5d808b0432ae5ff9e77783b81d2` |

Exact 55-file candidate manifest SHA
`88ba21c0c978947121e71534e45d624bbe020a03230cb541cb788ef1f4531ada`.
Independent regeneration on Pi byte-equal, source-audit checks PASS.
All compiler warning-line hashes identical between the three builds
(`ae455724c8383d09b259f15ba56850198622ae06cf5195023bbfac6206dc4642`),
including inherited objtool Rust core slice-copy fallthrough diagnostic;
no new frame-size warning. This is not a complete kernel stack bound.

Host actual adapter (mocked lower oracle/I/O) passed on cloud GCC14.2 and
Pi GCC16.1.1: 128 checked publications, 1 full census +127 conditional
omissions; 23 identity/error rejects, 3 map rejects, 6 in-flight I/O/fence/
revoke negatives, no false ack. Cloud ASan/UBSan pass with leak detection
disabled because LeakSanitizer cannot operate under the existing ptrace
sandbox; no leak check claim. Exact actual Rust FFI negative PASS signed
Rust1.100.1: all shorter allocation lengths, oversized lengths, null/
misaligned/aliased pointers, invalid run count/capacity, sparse/uninitialized/
out-of-bounds/overflow, unchanged failed outputs and correct four page
resolutions. Host test-only projection needed two inherited
`native_origins.rs` unit-test call sites updated from two to three
`Map::parse(..., false)` arguments for the inherited API; kernel sources
were not changed for this test compile. Actual staged parser SHA
`b737e5cc6be1ac8733b054f2dd97be7ba8501969cafb65de755337ea50f3b299`
equal to the host-test parser.

## Verified actual synthetic controls

Final module: admission **2/2** guests, **17** expected mount/refusal
checks, module-only flag has no effect, two fresh regular-file 128 MiB
images byte-identical after test; no serialized certificate.
Ordinary error injection **10/10**: sparse/dense, write completion and
checked flush EIO on first batch and after one successfully qualified
publication; also targeted read completion EIO after first publication.
The failed batch never adds ACK; latched repeat fsync/pwrite fail EIO.
Read EIO visibly latches `observed_error=1`. Every raw image changed only
allowed intended user DATA pages, no unrelated bytes, independent native
target/reserve/bitmap and stock native read-only byte verification.
Successful preliminary publication remains acknowledged where applicable.
No power-cut or real-disk recovery guarantee.

Final four-arm sparse/g1 smoke **4/4** passes. Fast has 1 first live
warm census, 63 omitted repeat scans, all 64 exact member-plan batch
comparisons (256 pages), 64 actual checked flushes and publications,
native raw/RO/readback/reopen parity. One sample **is not a speed result**.

An earlier candidate completed a smoke and 7 partial sampling rows before
review found a parser-level error observation edge occurred after releasing
write_lock. The final candidate notes the error **before unlock** and also
latches all actual lower bulk-read failures; re-Kbuild, retest admission,
EIO and smoke all PASS. The old partial matrix was explicitly cancelled
and excluded; [preliminary-excluded.json](preliminary-excluded.json) preserves
those rows separately. There is no claim of equal performance, speed or
production suitability from those preliminary rows; the final counterbalanced results below are
the only speed comparison used.


## Actual qualified writer mutation refusals

Two further synthetic guests (sparse/dense), already qualified by one
successful fixed-DATA pwrite/fsync, tried 15 ordinary VFS mutations each:
create, mkdir, hardlink, rename, unlink, open-truncate/append/direct,
truncate, chmod, timestamps, xattr, fallocate, writable mmap and unaligned
write. **30/30** refused EOPNOTSUPP. The second aligned DATA batch then
completed with ordinary checked fsync, no error/extra acknowledgement,
one live full warm census and one omitted census per guest. Whole images
exactly equal the independent expected two DATA batches; native named-file,
reserve/bitmap/LogFile and stock readonly actual-byte verification pass.
No raw/privileged external mutation was attempted (explicit contract
excludes it). A trailing empty line cleaned from the fault guest before
commit was separately confirmed compiled-byte identical with same path
and options (SHA `f09bfc5b3a4772f56d3f324b65c175ad2e0d211c40c48041eb780f77523be252`).

## Matched final comparison

Four arms in four full cyclic order rotations per density/group, identical
fresh 128 MiB regular-file NTFS native seed clones within each cohort. Same
guest executable and ordinary aligned 64×16 KiB revisiting pwrite workload
(1 MiB source DATA per run), fstat per call, g1 = fsync each call, g4 = fsync
each 4 calls, ordinary close/drain. All Road arms use the joint-best exact
batched empty native log and grouped exact control transport, scalar MFT
validation; only separate gated fast arm conditionally omits repeated native
census. `warm_ns` includes app pwrite/fstat/fsync/drain after mount/open;
`cold_ns` includes mount/open plus warm; neither includes VM boot. These
are synthetic workload latencies, not raw sequential disk-bandwidth tests.
Stock writes native metadata/timestamps, and in this test performs one extra
flush per run; stock is contextual, not a fully equal durability contract.

**64/64** final ordinary rows (excluding smoke), **48/48** whole-image
independent native mapping oracle matches on Road, **64/64** independent
native ntfsprogs named-file/reserve/bitmap + stock native readonly validation,
**48/48** ordinary fresh Road reopens byte-identical. Fast reopen contains
zero prior certificate/acks/scans; full mount admission still performed.
On 16 fast runs: 16 independent full maps (65,536 pages), 16 first warm
full native census, **624 actual omitted warm census** of 640 potential
(97.5%); 640 independent exact per-batch member plan comparisons
(4,096 submitted DATA pages total), 640 checked actual BIO-completion +
flush publications/ACK, zero mismatches/rejections/observed errors/pending.
Baseline and shadow each still perform 640 exact warm audits and 640
device flushes. Stock observed 656 flushes across its 16 runs. The full
cold admission, home/guard/control checks (all 38 pages per batch) and
checked fence stay intact.

Warm medians, milliseconds (lower is better):

| cohort | baseline | live shadow | fast NORMAL | stock ntfs3 |
|---|---:|---:|---:|---:|
| sparse g1 | 98.597 | 99.373 | 121.207 | 98.763 |
| dense g1 | 161.715 | 146.574 | **103.699** | 92.994 |
| sparse g4 | 43.118 | 56.856 | 51.449 | 44.883 |
| dense g4 | 65.238 | 72.713 | **55.983** | 48.226 |

Cold medians:

| cohort | baseline | live shadow | fast NORMAL | stock ntfs3 |
|---|---:|---:|---:|---:|
| sparse g1 | 174.864 | 175.074 | 204.707 | 144.184 |
| dense g1 | 306.466 | 324.305 | 261.544 | 130.377 |
| sparse g4 | 116.082 | 144.917 | 139.974 | 84.018 |
| dense g4 | 251.075 | 230.448 | 199.444 | 84.356 |

Mount/open separately:

| cohort | baseline | live shadow | fast NORMAL | stock ntfs3 |
|---|---:|---:|---:|---:|
| sparse g1 | 78.073 | 79.655 | 83.283 | 40.519 |
| dense g1 | 148.158 | 176.366 | 160.097 | 35.560 |
| sparse g4 | 75.213 | 84.365 | 84.218 | 39.603 |
| dense g4 | 186.222 | 164.053 | 143.461 | 36.130 |

Actual warm native census phase elapsed-time median, baseline → fast:
sparse g1 7.491→0.752 ms; dense g1 52.639→1.509; sparse g4 2.396→0.642;
dense g4 14.421→1.419. Whole warm guest CPU dense g1 100.744→53.353 ms,
dense g4 44.529→35.116; sparse g1 48.111→55.645, sparse g4 27.927→34.172.
Dense g1 warm median latency improves 35.9% and g4 14.2% vs baseline,
fast wins all **8/8** dense paired trials vs both baseline and live shadow.
Sparse medians regress 22.9%/19.3% vs baseline (fast wins 1/8 paired);
no general speed claim. Stock remains ahead in **14/16** matched warm
pairs; fast warm median latency is 11.5–22.7% worse depending on cohort,
and all cold paired stock timings are faster. This is a real improvement
for dense regular data, **not parity**. See per-call pwrite/fsync/drain/
block timing and paired ratios in the retained JSON.

## Next measurement-driven architectural boundary

The normal contract's major dense cost (repeating full immutable native
ownership census) is removed, with checked admission and flush preserved.
Sparse only saved ~2–7 ms of native census per 1 MiB test; first full 4,096
page map and repeated per-member/identity work plus guest/block scheduling
can overwhelm that reduction. Measure these phases independently before
changing them. A bounded extent/range equality resolver could validate
each complete immutable run and still compare every intended physical
member against both independent mappings, rather than repeating same Rust
run lookup for each neighboring page. Preserve exact checks and map/epoch/
owner binding; do not promote or remove checked flush/home/control proofs.
Separately profile cold native mount/empty-log/derivation/census and
retain complete cold admission. These are hypotheses; none was promoted
or benchmarked in this checkpoint.

## Reproduction and evidence

Use existing pinned signed lab root, exact stage manifests, private TMPDIR,
`RK_SWAP_MODULES`, `RK_SWAP_QEMU_L`, `RK_SWAP_BIOS`, `POOL_TIMING_LOCK`;
host nonroot; QEMU TCG no monitoring socket/network, attached disc only
a fresh 128 MiB regular-file clone. Run `stage.py`, `source_audit.py`,
the three independent Kbuilds, `admission_guest.py --module FAST`,
`fault_fast.py --module FAST`, `compare_fast.py --baseline BASELINE
--shadow SHADOW --fast FAST --density sparse dense --trials 4
--fsync-group 1` then g4; `mutator_guest.py --module FAST`.
`collect_evidence.py` checks complete rows, module hashes, full paired
order/seed consistency and all observed checked counters. See
`kernel-g1-results.json`, `kernel-g4-results.json`, `kernel-summary.json`,
`kernel-admission-results.json`, `kernel-eio-results.json`, and
`kernel-mutator-results.json`. No claims outside this synthetic contract.
