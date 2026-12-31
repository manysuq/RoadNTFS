# Wide aligned direct-only bounded request experiment

**Research only.** Separate stage from the exact live HOME Standard direct group candidate. The existing conditional NORMAL/no-outside-raw-or-metadata-writer contract, independent native/Rust maps, exact HOME/census/controls, cache and whole-device lease, checked completion and checked flush remain. No default, E2, strict, generic writable driver, atomicity or recovery claim. The actual tests use only disposable regular-file 128MiB fixtures in isolated QEMU. This is not a permission or mount authority change outside that lab.

## Why this path

The previous fixed 128KiB aligned data path executes full target and live HOME/control/FILE proof twice per syscall, regardless of bytes in the request, in addition to full group checks at open and checked fence. A 1MiB request can amortize those per-request costs across 256 rather than 32 independently checked pages. This expands the request envelope, not the group limit or the amount acknowledged by any particular successful fence. Compare per-byte throughput only using exactly the same bytes, logical data order and fence cadence, including on stock ntfs3. A 4KiB random application cannot benefit from automatically widening its request. Do not equate random 1MiB blocks with 4KiB random or direct with buffered.

## Concrete adapter invariants

- Both immutable load-time module Boolean `standard_direct_wide` and mount option `standard_direct_group_wide` must match; module/mount both false retain 32-page max, both true permit up to 256 pages. Existing group 4096 pages / 128 requests unchanged, fixed target 16MiB, existing exact synthetic topology/enrollment/admission and all unsupported op checks retained. No buffered fallback. EOF, alignment, zero/oversized input, VFS constraints, no metadata changes and ordinary EIO terminal latch retained.
- Actual request capacity is exactly its page count; allocate in syscall process context before inode/mount locks. One flex tail for at most one actual parent slot per page and one u64 physical address per page, checked sizes and compile-time alignment. A fence probe allocates only one page slot. `kvzalloc` allows standard kernel virtual allocation fallback without a high-order contiguity requirement; no plan memory enters a BIO vector, DMA mapping or physical-page translation. `kvfree` only after forced synchronous iomap completion and existing exact lifetime check. Slots are initialized before submitting actual BIO, no callback allocations, no retained cached request plan or stale receipt.
- Four u64 words cover maximum 256 pages; the shared portable coverage primitives check nonempty bounded ranges before arithmetic, special case whole 64-bit words, refuse duplicate/overlap atomically across all words. Each submission is still forward exact file_offset and range; all physical pages independently examined against the expected private array before the original lower transport. Refuse all previous invalid BIO flags/operation/device/map/callback cases. Additional cap check explicitly guards disk length subtraction.
- The callback retains the existing original iomap core context and callback, marks its own reserved exact first/count only after successful real parent status, under hook spin lock. Coverage must be a subset of issued pages; duplicate/inconsistent coverage latches protocol failure. On a normal EIO, refuse new actual submissions while existing parents drain. Original core callback invoked once after restoring its private data; no access to potentially freed bio/plan after original completion. Existing `is_sync_kiocb` + FORCE_WAIT keeps plan alive through original core completion, including failure; existing anomaly wait and inode_dio_wait retained. No custom asynchronous callback lifetime, alternate lower block transport, user-memory copying, or zeroing.
- Before a positive ordinary receipt: callback and slot counts match; exact issued prefix, finished subset, each actual slot's positive contiguous range partitions prefix and done bit; success requires full returned bytes, full submitted and exact finished coverage, including all unused tails. Any protocol error or partial/EFAULT/EIO is terminal and does not create positive receipt or durability ACK. The original independent own-page uniqueness and fresh live native FILE derivation for EVERY mapped page, before and after the request, unchanged. No map fast-path based on inferred contiguity.
- The group touched set and fence full exact current map and caches unchanged, actual checked flush required before publishing group durable serial, raw/native bytes verified independently after tests. Wider request changes neither semantics of accepted-but-not-durable writes nor partial-failure effects; an error can have overwritten valid DATA before terminal latch. No power-cut recovery or atomicity guarantee.
- This is designed for the exact signed 64-bit/4KiB lab kernel. No broader 32-bit/other-architecture qualification; compile-time slot/physical u64 alignment assertion. Full cumulative kernel stack is not certified by local frame measurement.

## Host proof (before kernel qualification)

The actual shared C coverage arithmetic tested directly against independent bool-per-page oracle with GCC on Pi aarch64. `cc -std=c17 -O2 -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all coverage_test.c`: 2,829,056 exhaustive valid ranges for every cap 1..256, duplicates and tails; 255 late-overlap conflicts including every word boundary, oversized/zero/UINT_MAX range inputs; 20,000 deterministic split/reordered callback histories, 79,920 callbacks, 3,902 modeled errors, 5,000 partial histories; 256 actual coverage slots reversed and all 256 individual missing-page corruptions. No sanitizer errors. See host-coverage-pi.txt.

These tests exercise portable coverage arithmetic and modeled callbacks only: **not** actual Linux core I/O, native filesystem write, cache exclusivity or durability. Signed exact kernel build and actual QEMU native/raw/reopen/fault tests required before any benchmark.

## Initial signed lab checkpoint (NOT full qualification yet)

Exact signed Arch Linux 7.3.8-arch1-1 Kbuild passed: staged manifest ac231597948df396a5ede975cf85e5bc6d2b70a019f6741d245568aebde8b0f5; module 70f38f80e4b3707a672fc99439cc2efb15b69efacda813ff22374cac4a38f53c. No new frame warning, old inherited Rust objtool fallthrough. Own measured local write iter/fence unchanged 208/88 bytes; hook submit 56→120, hook completion 56→104 (includes 6 saved pushes), no large stack arrays; not a cumulative kernel stack certification. All source hashes verified Pi/cloud. No module loaded on host.

Initial ordinary 10/10 narrow and wide flags, sparse bounded open-only/good/partial/write-fault/flush-fault. Each independently regenerated synthetic seed, so no assertion of same-seed RAW equality across those two commands (each row independently byte-exact). Two harness prelaunch parser-argument failures (no guest launched) corrected by disabling argparse abbreviation; exact module SHA assertion retained.

Special wide sparse bounded 8/8:

| Mode | ordinary receipts | explicit ACK | actual flush attempts | parent BIO/pages | spans crossing 64-bit word |
|---|---:|---:|---:|---:|---:|
| open | 0 | 0 | 0 | 0/0 | 0 |
| good sizes 33..256, including cross-run/revisit | 9 | 2 | 2 | 10/1120 | 6 |
| capacity 4096-page full group + refusal + next | 17 | 2 | 2 | 19/4097 | 17 |
| real later-extent write EIO | 2 | 1 | 1 | 4/131 | 1 |
| real checked flush EIO | 2 | 1 | 2 | 2/257 | 1 |
| actual user memory fault after 64 pages | 1 | 0 | 0 | 2/65 | 0 |
| actual later-page bdev cache alias refusal | 1 | 0 | 0 | 1/1 | 0 |
| 4 raced 256-page requests | 4 | 1 | 1 | 5/1024 | 5 |

Max actual single parent 256 pages (1MiB), not just an API cap. All complete parent counts equal callbacks; actual late extent EIO, error after exactly 64 pages changed (512 sectors in independently allowed failed range), the injected sector unchanged, no second group ACK, later attempts refused; actual user fault 64 checked prefix pages with no new receipt or ACK. Full image exact independent expected DATA modifications, including individually assessed known-allowed sectors on failed request; untouched metadata/control/log/bitmap/reserve, independently native read-only and fresh full no-write re-admission. No claim of rollback or power loss recovery.

Initial-results.json SHA f4bf7f53c2ee325196c4b5cb482a6e44cd317a2af652c2845b73cf89126b09df, original complete logs and source archive SHA d3f04047f6348d79b6d61ab4d4d868c3fd0756e473e4b5f1879ab462e10245a3. **Pending** complete ordinary 72 rows (52 bounded +20 full targeted), special 26 (16 bounded +10 full targeted), and 16 additional same-seed ordinary paired rows (8 exact pairs). The collector gates the benchmark on all this evidence. Width timing not started. Design: same 16MiB content and sequential or permuted 1MiB block order, same 4MiB/16MiB fence cadence, stock/road at both 128KiB and 1MiB requests, four counterbalanced same-seed runs per cell. A permuted 1MiB workload is not 4KiB random, and 1MiB calls are not equivalent to small calls or a new durability guarantee.

## Complete qualification — eligible for bounded byte-matched timing

114/114 actual signed synthetic QEMU rows passed collector, no false durable ACK, no raw/native/reopen discrepancy. Ordinary 72 independent fixtures (52 bounded,20 full targeted), each narrow/wide setting separately 36 rows, 330 receipts,22 explicit+4 implicit ACK,30 actual flush attempts,338 BIO/callback,462 pages,4 actual parent EIO and4 actual partial user failures,736 HOME calls. Those independently generated ordinary seeds are **not matched raw hashes across commands**. Additional 16 same-seed bounded parity rows (8 exact pairs sparse/dense good/partial/write-fault/flush-fault): each flag 24 receipts,8 ACK,10 flush attempts,28 parent/callback,90 pages,2 errors and2 actual partials; exact same-seed whole raw, native metadata/control/log/bitmap, counters, fresh no-write re-admission matched. Separate wide special26 (16 bounded,10 targeted full): 100 receipts,22 checked ACK,26 actual flush attempts,122 parents=callbacks,16,536 pages,76 real parent spans across 64-bit words,102 parents beyond old 32-page range, max actual parent256 pages,4 actual parent EIO and4 partials. Each of four late-extent EIO cases (both densities/full+bounded) wrote exactly512 permitted sectors while the injected sector stayed unchanged; one prior durable ACK only, failed pending group terminal. Each partial actual 64-page prefix accepted by lower layer but no new ordinary receipt or ACK. Full exact raw/native and independently stock RO and fresh full no-write re-open; actual later cache alias refusal, 4096-page cap, raced writes verified. No power-loss/rollback/atomicity or general native writer claim. Separate opt-in only, baseline unchanged.

Qualification result SHA 757d6fbf328bb97fd578b6e3796efe29715865002a65c9d89459aefd8ff32a5d, summary ab36b98c7feb9ed546f6f1d0d7b1e00516fd4b2f0bf15956e547a78cb3fe2660; collector ad9da9be0b279deb424354ceb142b9e3ab3c647388fd3187c0fbdf06f40b9c28. Original raw log/source archive SHA c98abaf3627ae1ce816dd5a793e1c6afe12dfaf7d5e9cfca2917131ad6e0ad05. Only the exact qualified bounded mode may proceed to the separately matched timing, no performance claim yet.

## Complete matched width benchmark (128 rows, 32 fresh same-seed quartets)

Exact qualified module 70f38f80e4b3707a672fc99439cc2efb15b69efacda813ff22374cac4a38f53c; qualification gate checks 114 passing rows. Same primary-only exact HOME bounded NORMAL contract in both Road arms. Same 16MiB content and logical 1MiB block order (sequential / deterministic permutation), **same 4MiB or 16MiB byte cadence** (4 or 1 explicit fsyncs), stock ntfs3 at BOTH widths, four counterbalanced same-seed trials per cell. Narrow: 128KiB ×128 calls; wide: 1MiB ×16 calls. Same total pages, same fence byte sets, same number of checked barriers, independent whole raw/native stock RO validation. Not comparable to 4KiB random, buffered I/O, or the earlier per-call cadence matrix.

Warm work median ms, four arms:

| Density | Work | Byte cadence | Road 128KiB | Road 1MiB | stock 128KiB | stock 1MiB |
|---|---|---:|---:|---:|---:|---:|
| sparse | seq | 4MiB | 86.705 | 48.903 | 42.259 | 35.973 |
| sparse | seq | 16MiB | 87.623 | 47.049 | 35.811 | 26.459 |
| sparse | permuted 1MiB | 4MiB | 101.154 | 48.591 | 46.226 | 31.663 |
| sparse | permuted 1MiB | 16MiB | 78.303 | 43.535 | 47.514 | 29.465 |
| dense | seq | 4MiB | 98.940 | 58.183 | 46.380 | 35.602 |
| dense | seq | 16MiB | 93.139 | 41.286 | 39.546 | 28.650 |
| dense | permuted 1MiB | 4MiB | 114.853 | 53.992 | 48.231 | 30.441 |
| dense | permuted 1MiB | 16MiB | 102.977 | 53.995 | 41.388 | 29.960 |

Wide Road faster in **32/32 paired trials**, 1.70–2.26× median gains. Best dense sequential 16MiB cadence 41.286ms versus 93.139ms, ~387.5 MiB/s under this TCG workload; stock same width 28.650ms. Stock wide faster than stock narrow 26/32; Road wide beats stock wide 2/32, stock faster 30/32, **no parity**. Road narrow beats stock narrow 0/32. Both Road arms 80 actual explicit ACKs/80 checked physical flushes, 131,072 mapped and actually submitted pages, zero errors; ordinary receipts 4096→512; BIOs/callbacks 4160→576; HOME calls 8352→1184. Exact same fence byte coverage, live/fence page maps retained. Wide actual max parent256 pages, 544 cross-word parents and 576 above old32-page coverage, no skipped page validation. Separate mount, pwrite, fsync, drain, total and individual samples in JSON. All 128 rows +4 separate smoke. No full journal/recovery/atomicity or general native writer claim. Keep separate opt-in, no default/main promotion. Next architecture focus is ordinary Standard recovery baseline and minimum necessary invariants rather than continually optimizing whole-volume lab validation after each request.

Result SHA 2d934f0e29dd1621bb831e24dbcfd1c71b921bb606cb6dcf5e4ab34096ed4bdd, summary c6daf2b1782217190a6ac6ddbbd8a199f0da3962dad0a340f7bb0f83bca46ecd; original full raw logs/source archive SHA e73bd319ce2b70316b40e378ce26add1b3b1bd6e993d7e48a1458304a7b95bda. Smoke excluded from matrix.
