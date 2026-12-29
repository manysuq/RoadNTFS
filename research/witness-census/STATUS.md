# Unbuilt follow-on: exact live MFT comparison in bounded folio batches

The current measured reference remains [#68](../witness-transport/RESULTS.md).
The [partial #67 profile](../witness-profile/PRELIMINARY.md) found the dense
full live MFT census consumed about 62 ms in a 64-write run versus about
9 ms on sparse. This is worth investigating as a metadata-size dependent
cost, not a random tuning knob.

## Distinct from existing #59 and #67

[#59 exact stream census](../registered-sf/CENSUS.md) already avoids
re-copying the complete MFT snapshot on a witness hit: it resolves every
logical MFT group, independently checks each current coherent sb_bread
buffer against its previously validated bytes, and on any mismatch
re-captures and runs the full original audit. It still independently
establishes both bitmap locators, both live bitmaps and the full context
key. #67 caches only exactly bound deterministic native predecessor and
checkpoint postimages, never a successful live read. Neither optimization
makes the current MFT immutable.

The distinct proposed optimization is bounded, **fresh** page-cache
lookup grouping, so a contiguous sequence of live MFT comparisons is
not repeatedly looking up one buffer-head cache entry at a time.
No second raw snapshot is introduced on hits. No retained folio/BH
reference or successful comparison survives the call.

## Exactness and coherence proof obligations

The generated Rust candidate still computes the same current logical-to-
native group resolver for every group, never skips a logical record, and
compares protected origin/guard substitutions exactly as the reference.
Only physically and logically adjacent live groups may enter one bounded
span, with precise final partial-record length. The complete input
witness, bitmaps, key and mismatch/full audit path remain the #59 path.

For the hot span, the proposed C implementation:

1. Obtain at most the bounded current page-cache references through
   the actual block device mapping, using filemap_get_folios_contig.
2. Independently track the next exact expected index, not the iterator's
   progress as proof of coverage. Under a trylocked folio verify its
   current mapping, index, 4 KiB size and one mapped buffer of the same
   block/device. Trylock this BH and recheck all needed state before
   comparing each requested byte with the immutable saved reference.
3. Drop the locks and **all** temporary folio references. A hole,
   invalidation, contention, unsuitable or unverified BH must use the
   existing scalar sb_bread-based comparison for that exact block. It
   cannot advance the comparison without observing those bytes.
4. Any actual mismatch returns a miss and reaches the retained full
   capture/audit; a read error propagates. A shadow mode must run the
   independent scalar comparison over each candidate span and demand
   the same result. This is an ordinary positive control.

The version-matched prepared kernel headers showed the exported
filemap_get_folios_contig and __folio_batch_release APIs, the block-device
bd_mapping member, and the folio/BH trylock helpers. The remaining proof
work includes the actual 7.3.8 folio/BH detachment and lock/lifetime
semantics, not merely the presence of these interfaces. See the [Linux
Memory Management APIs](https://docs.kernel.org/core-api/mm-api.html)
and the matching upstream fs/buffer.c and mm/filemap.c source. As for #59,
the live audit is not a coherent snapshot against an unsupported external
raw writer on the mounted block device. No additional assumption about
immutability of the MFT is allowed.

## Status and next test

The candidate staging script was saved and syntax-checked on the
persistent Raspberry Pi checkout; it was **not compiled or exercised**.
The disposable cloud executor reset before the build. The experiment is
not ready for use, no speedup is asserted, and the normal driver/source
manifest has not been edited.

Next once the cloud environment is stable:
- Review the candidate source/staging anchors and exact lock/ref lifetime
  against the matching primary kernel implementation. No permanent
  coherence pin, no stale cached comparison, no weakening of input
  coverage or fallback. Build and fix only on the explicit isolated stage.
- Connect the control/candidate flags to the existing clean matched
  harness. Measure the same grouped-census-module baseline (#68 behavior),
  candidate, and native ntfs3 in both sparse and dense; separately collect
  actual hot/fallback page counts, spans, batches, complete census byte
  counts, live hits/full audit and elapsed census time, along with app
  CPU/wall and unchanged I/O counters.
- Shadow every grouped comparison with the original scalar path; verify
  the complete final native image, independent native readonly and clean
  Witness reopens as in #68. If grouped lookup/locking does not save
  meaningful actual work, retain the original stream comparator.
- No fault/cut, real disks, capability forgery or production change.
