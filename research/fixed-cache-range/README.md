# Preserve unrelated clean folios on bounded fixed-home overwrites

The qualified experimental F write still waits for the entire file's old
buffered writeback under the existing inode + invalidation locks. After a
successful writeback only the changed indices need eviction: F cannot
change native size, FILE identity, the runlist, or unrelated DATA bytes.
The confirmed 1–4 page range is aligned, fits the registered file and
uses a 4 KiB page/cluster fixture. This replaces complete-file eviction
in the real experimental writer; no change to redo barriers or the
read-only production-default filesystem.

Three rotated triples compared identical guest binaries, matched image and
payloads, and both Road variants in one actual module. Start with a fully
read/warm 16 MiB file; perform eight 16 KiB writes plus eight fsync;
after each, pread **the entire 16 MiB through Linux VFS** and compare it
with a userspace expected copy. Include clean unmount in total. Check
both complete files independently with external NTFS tooling and verify
unchanged volume allocation. Timing excludes initial warmup and module load.

| Outcome | Whole-file eviction | Range eviction | Stock ntfs3 |
|---|---:|---:|---:|
| Physical read, after warmup | 131200 KiB | **256 KiB** | 0 KiB |
| Physical write incl native handoff | 624 KiB | 624 KiB | 192 KiB |
| Flushes | 58 | 58 | 9 |
| Marginal median elapsed incl handoff | 27.12 s | **1.39 s** | 1.31 s |

Range/whole time in pairs: 0.0590 / 0.0591 / 0.0399 (median ~17×
improvement). Range/ntfs3: 0.771 / 1.532 / 0.925. Warm scan performance
now varied around stock on this guest; this is **not native pure-write
parity**. Only 128 KiB was written versus 128 MiB of verified logical
reads. No new power-failure or production-volume guarantee.

After promotion to the experimental default, a separate ordinary split-MFT
QEMU run kept the same inode and multiple file handles through two S and
four F decisions. Live checks, cold no-edit remount and stock ntfs3 both
passed (`UNIFIED_LIVE_STOCK_PASS split attempts=6 S=2 F=4 target
f3195c2b0bafdb03`). This is a functional regression result, not a fourth
benchmark sample.
