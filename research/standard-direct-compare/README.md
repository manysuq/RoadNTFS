# Direct Standard: exact live cohort comparison

Actual separate physically read-only kernel module on the #83 gate. Initial
complete trusted current capture, all #74/#82 admissions and byte-for-byte
initial current equality are retained. The capture materializes a bounded
immutable physical read plan covering every native payload byte exactly
once, excluding only trusted framing (which is not found on disk).
Complete initialized MFT (including unused FILEs and partial final group),
both bitmaps, all root named I30 INDX, UpCase, complete $LogFile, mirror,
control and boot. Each physical and wire range is disjoint and bounded;
the actual read plan is derived only after the full current audit passes.
Independent host native mapper computes every (physical, wire-offset,
length) and checks actual raw bytes, count, byte/page totals and SHA of
the exact same three LE64 order. The plan carries no write permission.

Repeated comparison holds the mount serializer, gets current contiguous
folio batch refs, locks each folio, validates mapping/index/size/single
BH/uptodate/no dirty/no writeback, locks the sole BH and rechecks before
direct comparison. References and locks are released on every exit.
If a hot reference is unsuitable, use #83's exact current locked scalar
read, never the older unlocked scalar shortcut. Unequal bytes are a
failed cohort, not a reason to waive or reuse prior state. No repeated
hash/copy/decode in grouped passes. A separate scalar shadow re-reads
and compares every byte with #83 full locked copies. No stale cache
certificate, no generation-based skipping. The physical block device
and superblock remain required read-only; old writer stays unavailable.

## Actual clean QEMU checkpoint

Kernel 7.3.8-arch1-1, Rust 1.100.1, QEMU 10.0.13 TCG. Built source
b375ed8; module SHA256 3ffd0495d4f4bbdc60417e8c2ec8ba8aeb30cbb1f4d8a61debacc609eca88aaa.
13/13 pure tests including all #80/81/82/83 regressions. Independent
fresh sparse and dense synthetic images, two ordinary mount/unmount
cycles per image. Each mount performs 64 grouped passes and 64 full
scalar shadow passes, alternating the order. The initial capture
warms the complete cohort. Every pass has identical complete coverage.

| profile | payload B/pass | pages/pass | plan spans | scalar 64 ms cold/warm mount | grouped 64 ms cold/warm mount |
|---|---:|---:|---:|---:|---:|
| sparse | 2,475,536 | 607 | 9 | 541.53 / 525.45 | 123.44 / 118.56 |
| dense | 3,733,136 | 914 | 60 | 837.50 / 770.78 | 193.90 / 170.74 |

All 194,688 grouped-page observations were legitimate hot current
folio references; 0 fallback in these fixtures (the fallback remains
strict, no sampled or relaxed bytes). 1,589,420,032 exact payload bytes
compared across the grouped+scalar passes in this matrix (both modes,
4 mounts); exact independent physical plan for each, 4 normal RO
mounts, 2 independent native stock RO reopens, native DATA and reserve
exact, zero disk writes/flushes, both whole images unchanged. Raw
numbers in results.json, source manifest in tested-sources.json.

This is not a pwrite/fsync timing comparison, not a writable lease or
a crash-recovery qualification. The measured repeated warm exact
transport itself is now 1.85–1.93 ms per sparse pass and 2.67–3.03 ms
per dense pass on TCG, rather than #83's full repeated 100–190ms
copy+bind+decode. A real separate writer still needs exact current
candidate plan, the native guarded sink, timestamp rank and checked
dirty/close lifecycle. No other mode changed.

