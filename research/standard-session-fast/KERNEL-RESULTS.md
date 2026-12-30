# Conditional NORMAL fast checkpoint (matrix pending)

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

## Verified actual synthetic results so far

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
production suitability until the final counterbalanced matrix and its
independent verification finish.
