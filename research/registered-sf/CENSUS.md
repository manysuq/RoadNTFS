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
new synthetic regular image, with 1024 additional distinct native files
(resident and nonresident), never writes a mounted raw disk.
Initial preliminary ordinary mixed guest checks passed; final matched
qualification is underway. No shipping or interrupted-operation claim.
