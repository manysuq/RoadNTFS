# Reduce repeated strict MFT audit read calls without changing proof

For strict 4 KiB cluster / 1 KiB FILE-record geometry, ownership audit used
one small parser->kernel read for each record, even four in the same buffer.
Now retain a private 4 KiB **raw** scratch group for the duration of one
monotonic validation pass, read each verified MFT physical block once, then
fix up and validate each individual record in its own 1 KiB slice. Cache
key is the logical MFT record group (not physical LCN, so pathological
physical aliases cannot reuse already-fixed USA bytes). Caller must visit
each record exactly once in order. Entire physical block mapping is proven
by `mft_block`, old-overlay blocks copied when present, no persistent cache,
no skipped active bitmap/sequence/runlist/ownership checks. If geometry or
mapping does not support grouping, use the exact previous per-record reader.
No code changes to initialized-size policy, journal format, barriers,
write ordering, recovery decisions, external I/O or native RO default.

## Evidence and performance

Three new unit tests compare **every** record's bytes/error with serial
reader on regular simple/complex NTFS fixtures; compare a torn/corrupt
live MFT group both with and without exact logged old overlay; and ensure a
forged repeated physical MFT mapping is re-read by logical group rather
than using fixed-up cached bytes. 110 runnable model tests PASS with
checked arithmetic (2 prior ignored). Actual smoke full eight ordinary
batched workloads and native/raw proofs PASS.

Dedicated diagnostic modules (not candidate runtime) with identical
instrumentation and independent native/raw pwrite proof, 3 runs each:
logical parser reads 2641→922 (−65.1%), ownership scans still exactly 2,
inclusive ownership median 4.836→3.599 ms (−25.6%), read inclusive
4.252→3.041 ms. Profile intervals are inclusive and overlap; flush times
also varied. All 9 internal durability flushes and 36 CRC calls unchanged.
Evidence `results/audit-group-profile-{before,after}.txt` from separate
local diagnostic branches `efd4e15` and `0dd736a`.

Six actual interleaved full pwrite+fsync+syncfs trials each with identical
seed and 45389-byte fully initialized payload, old and new **both** mounted
with `experimental_journal,experimental_batch_alloc`. Native control same
logical bytes, allocation and initialized/logical size, but different
native logging/slack semantics. All 18 trials independently verified.

| Mode | Median / range ms | Median pwrite ms | Write requests/sectors/flush |
|---|---:|---:|---:|
| Prior batch, per-record audit | 48.665 / 47.094–387.765 | 43.711 | 22 / 416 / 10 |
| Grouped MFT audit, batch | 47.535 / 44.295–388.095 | 43.561 | 22 / 416 / 10 |
| Stock ntfs3 | 18.803 / 17.989–20.075 | 16.261 | 11 / 144 / 3 |

Both Rust variants had one much slower round-5 trial (~388 ms) with identical
I/O counts and verified results. Retained all samples, no post-hoc filtering.
Median elapsed −2.32%, 5/6 paired rounds faster; overlapping ranges and
high variability prevent a general latency claim. The logical read-call
reduction is directly measurable and preserves all proof/flush checks.
Native remains about 2.53× faster in the same API workload. See
`results/audit-group-write.csv` and `.txt`; exact module hashes in report.
Reproduce with prior *batch-capable* module verified by SHA in private
`tmp/bulk-bench-baseline.ko`, `RNTFS_CPUSET=8-9 python3 scripts/bulk-bench.py
--baseline-sha <prior SHA> --rounds 6 --workload write --prior-batch
--output audit-group-write.csv`. Only regular private disposable QEMU
images, no host devices/mounts/modules/system settings/real user files.

## Completed extended regressions

Fresh full five-suite sequence completed exit 0. Batch phase suite: 57
actual sector faults and six synthetic mixed sector images, exact
whole-volume serial recovery. Previous serial allocation kind7: eight
actual rollback/finalization cuts plus PREPARED failure and malformed
bitmap/BadClus/active-file/owner/log refuses. Original ownership tests:
six preflight plus six pending old-overlay touched MFT block aliases, full
image SHA unchanged. Original plain nonresident unlink1..3: twelve actual
rollback/finalization cuts plus PREPARED failure, interrupted rollback,
retirement/reuse and corrupt aliases/witness refusal (unneeded 256 MiB
wide test skipped in this specific regression). Original allocated-I30
unlink1/2: ten actual rollback/finalization cuts plus PREPARED failure,
interrupted rollback and boundary/corrupt log/owner checks, including
actual valid internal-separator refusal. Native stock mount/statfs and raw
oracles pass. No preboot retries in this five-suite sequence. Evidence
`results/audit-group-regression.txt`, `scripts/audit-group-regression-one.py`
wraps the named older tests with the same bounded real boot-panic-only
retry and 4 GiB disk guard.
