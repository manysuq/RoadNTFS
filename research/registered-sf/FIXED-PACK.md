# Exact fixed WAL packing and late fallback checkpoint (research)

Based on [the fully ordinary-qualified #61 canonical fixed pipeline](FIXED-PIPELINE-RESULTS.md). This changes neither default kind-1 F nor default S. Both new options are explicitly opt-in on the bounded regular-file synthetic research profile. No real media, unrestricted filesystem, or interrupted-operation qualification; all unclosed selected fixed kinds still refuse mount.

## Where the extra writes come from

For one 16 KiB F (four physical pages), the raw #61 kind-2 route writes
32 KiB full OLD+NEW bank, 16 KiB DATA HOME, 8 KiB replicated D and
4 KiB native FILE/SI HOME on the split MFT test, 60 KiB per transaction.
64 such writes plus the two C checkpoints (16 KiB), H OPEN/CLOSED
(16 KiB) and native dirty/clean guard (16 KiB) give 3888 KiB. Stock
writes about 1536 KiB on the same logical 1 MiB workload.
137 actual flushes vs stock 65; the two stable phases per new decision
remain essential on this device interface. Do not equate complete I/O
with persistent I/O or call one certificate/data fence equivalent.

Dropping OLD outright is not a semantics-preserving optimization of
this format. A selected F retains *complete* OLD and NEW physical
postimages; after partial native HOME some original sectors are already
overwritten, so exact prior/mixed byte validation cannot be constructed
from native HOME alone. A prior checksum or a probabilistic digest is
not the same exact OLD witness. The new path therefore never discards
any byte of either image. Incompressible arbitrary bytes still require
their full storage; reducing amplification universally requires a
different proven ownership or recovery architecture (e.g. the existing
S shadow exchange where its native map fits), not a misleading
compression result or changed integrity contract.

## Lossless representation

`joint_fixed_pack=1` requires `joint_fixed_pipeline=1` and
`joint_fixed_wave=1`. Build the complete candidate raw physical
OLD+NEW body exactly as before (2, 4, 6 or 8 pages; hidden terminal
suffix included). The Rust fixed-pack module uses a bounded dictionary
of exact 256-byte stripes, identified by *full* byte comparison;
hashes only accelerate probes and are not equality or integrity facts.
The on-bank header FPC1 (16 bytes), first-use stripe indices (one byte
per stripe), and exact dictionary stripes can represent any such body.
Choose packing **only** if the physical padded storage occupies at
least one page less than raw; otherwise fall back to unchanged kind 2.
No allocation or outside compression library. The existing typed
descriptor scratch stores the encoded bank, and a canonical decoder
walks and checks every resulting byte against raw OLD+NEW before D
publication. No additional per-transaction DATA staging buffer.

Packed D is explicit kind 3: exact used-byte length at 1672 and CRC32
of the entire padded stored prefix at 1676. Its raw OLD CRC, NEW CRC,
whole raw WAL CRC, and existing full selected DATA vector are unchanged.
The canonical decoder checks bounded dimensions, zero padding, unique
dictionary entries, indices in first-use order (no missing/unused
entries), and reconstructs the exact raw logical length. An older
module refuses unknown kind 3. Clean mount reads only the admitted
bank's padded prefix, verifies stored CRC, then reconstructs the full
OLD+NEW and verifies all existing raw CRCs and exact native NEW HOME;
the CLOSED and exact C checks remain. No disk-supplied physical pointer
is used. The prior active WAL remains immutable until the next stable
selection; ordinary admission/drain compares that retained bank's
exact stored representation and the full raw DATA HOME as before.
No change to the two WAL fences, native DATA/FILE completion,
layout transitions, complete native admission and census, or C/H
durability/replication. Unclosed selected kind 3 still refuses open.

If the four OLD pages are independent random bytes, and the NEW pages
have 256-byte repeats as in the older matched test, the predicted
dictionary takes five pages instead of eight: 3120 KiB instead of
3888 KiB for 64 F decisions. Both OLD and NEW incompressible: no packing,
no byte/flush reduction. Thus the relevant comparison is matched
repeating NEW versus independent high-entropy NEW, with the same
random starting native seed and explicit raw fallback; the entropy is
not changed to make the experiment look fast.

## Do not checkpoint a hypothetical S

`joint_fixed_late_checkpoint=1` requires the existing fixed pipeline.
The earlier policy-1 path could drain a prior fixed decision before
even asking whether a proposed S native FILE fits. If pure reconstruction
then returned ENOSPC, it fell back to F and had wasted the previous
checkpoint. The route and exact old/future mapping are unchanged.
Attempt only that pure builder first. No native writes, selected
ownership mutation or parser publication occur there. On a qualified
native-capacity failure, the chosen fixed route has the exact same
physical ownership and can pipeline with its predecessor. On a
*feasible* S, drain and durably publish C before any actual native
admission/ownership change or DATA write; the pure builder's previously
derived old/future bytes are still exact because checkpointing changes
neither selected layout nor timestamps. Keep all existing error returns,
relative and native capacity restrictions, and full live census.
No cleanup of a pending S is bypassed on F. An actual S still uses the
original stable ownership boundaries. Default early checkpoint retained.

## Gates

Pure Rust canonical codec roundtrips across all four geometries,
incompressible fallback, exact collision equality and bounded shapes.
A separate independent Python literal first-use dictionary model encodes
the full physical image, including bank unused-tail preservation,
padded CRC and selectors. Same-module normal clean matrix uses random
starting native content, 64x16 KiB per-call fsync, repeated or SplitMix64
high-entropy new content, raw pipeline / packing option / stock
ntfs3. Includes final native drain. Assert actual stored bank lengths,
all two-barrier/C witnesses, exact native data, complete Road postimage,
and independent stock readonly readback. Mixed/partial/native capacity,
affected-page clean refault, two Road sessions and worker regressions
exercise packed and raw choices. Separate matched early/late pressure
pairs share the exact same starting image and expected route sequence.
No new interrupted I/O experiments.
