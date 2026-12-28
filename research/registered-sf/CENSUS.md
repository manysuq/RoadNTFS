# Exact live MFT and bitmap census witness (RTL5)

This extends the canonical direct-source module. RTL5 disk format and
all current/future native FILE, SI, DATA, WAL, replicated D/C and fence
ordering stay unchanged. Ordinary synthetic guests only.

The previous native origin census is retained exactly (mode 0). It reads
and decodes every native MFT record separately, substituting the same
immutable protected origin/guard groups, independently derives both
allocation bitmaps and verifies all protected allocations against every
native record and nonresident data mapping. Even after affine future
proof in #58, this is repeated for each registered S/F admission.

## The exact equivalence boundary

Mode 1 captures the complete canonical input to that same audit one
native 4 KiB MFT group at a time (record size 1 KiB). It uses the actual
validated MFT physical mapping and identical protected-group substitutions,
with only the initialized record count in the final group. Every original
logical MFT record byte, live bystander, inactive record and both current
bitmap prefixes is included. The bitmap locators are still rederived
and checked from current canonical native records 0 and 6 on every
admission. Full census decodes the captured canonical records, preserving
the original error semantics and complete owner/alias/bitmap validation,
without repeating each individual disk read.

Mode 2 (default) does exactly this live capture, then reuses the full
audit result only if all inputs match byte-for-byte a previously fully
validated witness in the *same* mount. The complete serialized key
contains native geometry/flags, record count, MFT map including every
fixed backing-array entry (the original Rust Eq sees unused entries),
origin stream sizes and spans, owners/sequences/range hints, plan and
guard/control/mirror locators and both freshly derived bitmap locators.
Raw canonical MFT bytes, both bitmap prefixes, key and zeroed padding
are compared in full. No checksum, partial-page probe, generation-only
assumption, presumed immutable live MFT, or unchecked hidden namespace.
For a hit, the complete deterministic inputs to the retained full audit
are equal to its previous successful evaluation. On *any* difference,
the full audit is evaluated over the new captured bytes; only success
publishes a new witness. An error invalidates the previous witness and
propagates. The original owner census and exact current checkpoint
verification still precede DATA publication. Mode 3 adds the original
per-record full audit even on a hit, an ordinary independent witness.

The mount-private exact witness and capture memory are bounded to 4096
MFT records (two buffers, each records*1024 + 16 KiB, at most
8 MiB + 32 KiB combined); resource allocation failure or an oversized
census retains the complete old audit, never permits unchecked writes.
Mount setup starts invalid, ordinary close/fail releases both buffers;
all write admissions are serialized under the existing mount writer lock.
The exact captured bytes are not an atomic snapshot against unsupported
concurrent external raw block-device modifications; no claim beyond the
same coherent mounted-block-device authority assumed by the existing
ordinary validator. No new mutation of native file namespaces permitted.

census_trace reports record count, exact MFT read calls, record decode
calls (including the bitmap/owner anchors), witness comparison scope,
hits, full audits, group reads, memory and elapsed nanoseconds.
census.py compares all three modes using same module/seed and exact
native oracle, a separate dual witness, and native stock read-only
reopens. It includes a dense fixture made using ordinary ntfscp into a
new synthetic regular image, with 1024 additional distinct resident native files, plus the pre-existing nonresident anchors and alias probe; never writes a mounted raw disk.
The completed ordinary matched evidence and its subsequent streamed optimization are documented below. No shipping or interrupted-operation claim.


## First qualified exact snapshot witness

One module 56390d1e37261308e3e41f12be5a739eddc84f7c50154ec1698d056b6b5e538f:
four ordinary triplets, 12 exact 128 MiB postimages with the native
oracle and independent stock read-only reopens. The initial proposed
mixed resident/nonresident dense root layout was refused during mount
before any DATA or decision; a resident-only 1024-bystander fixture
qualifies 1101 initialized native MFT records without changing the
mount gate. Every triplet has exactly equal guest write sectors/flush
counts, routes, SI and native DATA.

| case | MFT records | read calls scalar/grouped/witness | decoded record calls scalar/grouped/witness | common write-admission census ms | sum fsync ms |
|---|---:|---|---|---|---|
| 0-mixed | 73 | 804 / 204 / 204 | 936 / 936 / 328 | 5.21 / 6.46 / 7.27 | 58.92 / 62.07 / 67.21 |
| 1-pressure | 77 | 2546 / 646 / 646 | 3116 / 3116 / 396 | 24.25 / 29.87 / 16.22 | 234.50 / 217.57 / 228.11 |
| 2-dense | 1101 | 41458 / 10374 / 10374 | 42028 / 42028 / 4492 | 161.49 / 253.74 / 143.22 | 395.34 / 465.00 / 361.91 |
| 3-wide | 73 | 804 / 204 / 204 | 936 / 936 / 328 | 8.76 / 7.29 / 4.37 | 184.46 / 149.77 / 166.65 |

Dense witness skips 34 repeated full decodes; the original live read /
full proof becomes exact snapshot equality. However re-copying all
1.1 MiB raw MFT bytes on every hit and comparing the second full buffer
still carries substantial CPU/memory cost. This experiment is a starting
point, not optimal: live exact comparison can be streamed from referenced
coherent block buffers against the already validated witness, avoiding
construction of a second full snapshot on hits. Retain the full new
capture and complete validation on a mismatch.

## Stream exact equality, not a second MFT copy on hits

Subsequent direct source change makes the witness path compare each
current native group against its already fully validated raw record bytes
using an exact read-only coherent buffer-head comparison. Capture and
compare share the same validated logical-to-native group resolver. Each
referenced sb_bread buffer is compared in full (or the precise actual
records of the final partial MFT group); the same immutable origin/guard
substitutions are compared directly too. No current record byte is
skipped, no digest or stale-cache assumption. The protected block reader
does not write or hold pointers after brelse.

Only after **all** current canonical native record bytes equal the
saved witness may the exact saved records 0/6 be decoded to rederive
both native locators and read/compare both current bitmap prefixes.
The full current serialized context key is independently rebuilt and
compared. Any mismatch on group bytes, bitmap bytes or key triggers
capture of an entirely new exact snapshot and the same complete native
audit, updating the witness only on success. A read error propagates,
never becomes a cache hit. Mode 3 continues to run the original complete
per-record native audit even on exact hits. Mode 0 and mode 1 remain
independent reference and grouped full scan controls. Two bounded
buffers still allocated per mount; only the full cold/miss evaluation
writes the whole current snapshot. The live comparison is exact,
retaining equivalent full-input validation, but now avoids ~1.1 MiB
per dense hit of raw MFT byte copy into a second buffer.

The initial snapshot results above are from the preceding source/module,
kept as a measured architectural intermediate, not attributed to the
stream compare implementation. Final ordinary measurements below use
the revised module and unchanged RTL5 wire format.


### Streamed witness matched initial results

Revised canonical module SHA256 78a259ff30cfdf2a3250baa59945a6e6b2d02c31281176e6d7565dd41fee6c0e.
All 46 staged source hashes checked against the actual cooked input tree.
The two initial pressure triplets use the exact same module and native
seed for scalar, grouped-full and streamed witness, with the same target
geometry, exact complete postimage, native SI and stock readback.
Read calls count the coherent reader invocations, not physical hardware
I/O. All modes preserve write-sector/flush counters and route sequence.

| case | MFT records | read calls scalar/grouped/streamed | decoded calls scalar/grouped/streamed | write census ms | sum fsync ms |
|---|---:|---|---|---|---|
| 2-dense | 1101 | 41458 / 10374 / 10374 | 42028 / 42028 / 4492 | 182.69 / 240.10 / 48.32 | 392.63 / 466.19 / 244.77 |
| 1-pressure | 77 | 2546 / 646 / 646 | 3116 / 3116 / 396 | 22.62 / 30.21 / 8.07 | 218.80 / 241.05 / 202.64 |

On the 1101-record pressure fixture, 34 ordinary selected transactions
and four cold full validations, 34 exact live witness hits; decoded
record calls 42028→4492. Common write census time 182.69→48.32 ms,
total summed fsync calls 392.63→244.77 ms in this matched triplet,
37.65% lower. Grouped-full scanning alone is not a speed improvement.
Unlike the initial snapshot design, stream compare avoids bulk
copying all those unchanged raw bytes on every hit. No reduction in
full byte validation, native SI persistence, write ordering or flush
count. This is a scoped ordinary TCG observation, not real-device throughput.


### Wide and repeated dense qualification

The wide 4099/2048-page matched partial-EOF staged case retains a real
2047-page S transaction and ordinary S/F4 readback. The identical
dense 1101-record pressure workload is repeated in reverse mode order
with the same final module. Each triplet independently matches all
native postimages, guest counters, DATA digests, and stock native
read-only reopens.

| case | MFT records | read calls scalar/grouped/streamed | decoded calls scalar/grouped/streamed | write census ms | sum fsync ms |
|---|---:|---|---|---|---|
| 3-wide | 73 | 804 / 204 / 204 | 936 / 936 / 328 | 9.38 / 6.40 / 2.81 | 163.94 / 154.33 / 159.51 |
| 2-dense | 1101 | 41458 / 10374 / 10374 | 42028 / 42028 / 4492 | 154.42 / 221.97 / 56.68 | 342.73 / 408.51 / 268.18 |

Both dense matched trials reproduce the exact read/decode/full-check
reductions. Write-admission census 182.69→48.32 / 154.42→56.68 ms,
fsync sums 392.63→244.77 / 342.73→268.18 ms (37.7%/21.8% lower in these
two scoped trials). End-to-end warm intervals include mandatory full
post-ACK file verification and vary. The earlier whole-snapshot
approach reduced decoding but consumed much of the benefit copying raw
bytes; this live exact streaming path is the measured improvement.
No general physical-disk, arbitrary namespace or interrupted-write
qualification.


### Mixed and dual full-census witness

Small aligned mixed 1–4 block F and S profile, same three-mode match:
73 native records, reads 804/204/204, decoded 936/936/328 for
legacy/grouped/streamed; summed fsync 58.87/62.00/56.81 ms.
Dense mode 3 (streamed comparison plus original complete full per-record
audit) on 1101 records: all 34 selected transactions hit the exact
witness while each independently ran the old full audit, and four fresh
mounts each performed both full validation paths. Independent exact
raw image and stock native reopens pass. This does not claim altered
live bytes under unsupported outside-device writers have been tested.
The equality/miss design rejects such equality and invokes a full
new snapshot audit on any observed difference.

Final streamed source qualified in five matched triplets (including
reversed dense repeat) plus one dense dual witness: 16 exact 128 MiB
postimages, 388 pwrite / 382 fsync, 64 Road mounts, 16 stock read-only
reopens. The previous snapshot intermediate separately qualified
12 exact images (252 pwrite / 246 fsync), not counted as stream mode.


Five retained prior S-only ordinary native regressions with final stream
module **default** census_mode=2 and tracing off, including the actual
2047-page partial EOF S window. All exact full native images and stock
read-only reopens matched. Final stream totals: **21 exact 128 MiB
postimages, 428 ordinary pwrite / 412 fsync, 84 ordinary Road mount
cycles, 21 independent stock ntfs3 read-only reopens**. With the earlier
whole-snapshot intermediate, 33 exact image runs overall. The two
dense matched trials establish a large reduction in repeated full
native validation work and lower paired fsync sums, with the same
durability ordering and guest write/flush counts. No arbitrary-device,
namespace allocation/growth or interruption qualification; the
full-input witness is specifically a bounded registered-profile research
optimization. For future general mutable file operation support, any
new owner/layout/namespace mutation must retain complete live input
comparison/revalidation and formally expand the underlying admission
proofs; this is not a generic NTFS certificate.
