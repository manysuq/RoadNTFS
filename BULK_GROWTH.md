# Bounded atomic bulk allocation growth (kind 46)

Experimental custom-journal writer only; native read-only default. Existing
strict ordinary unnamed nonsparse/uncompressed singly-linked nonresident DATA
with 1–4 physical 4 KiB clusters, 1 KiB FILE records, existing strict resident
I30 parent leaf. A single `pwrite` extending past EOF, `O_APPEND`, or `ftruncate`
mapping to 5–12 clusters (up to 49152 bytes) now allocates the whole new
suffix in one transaction. This is not a sequence of separately committed
small growth operations. Original physical prefix may be fragmented; the
newly allocated suffix must be a contiguous group of free clusters whose
native bits reside in one physical `$Bitmap` block. Prefer adjacent extension
of the final physical old run, otherwise scan bitmap for the first sufficiently
large contiguous free group within one bitmap block. ENOSPC if no supported
group, EOPNOTSUPP for unsupported geometry/attributes. Every chosen physical
block, not merely its bitmap bit, is independently ownership-proved from
all active initialized MFT records and named/unnamed attribute runlists.

Old 1–4 mapping APIs and journal kinds retain their exact prior bounds. A
separate const-parametrized 12-cluster mapping view is used only for the new
operation; the existing dynamic cache capacity is verified preflight and
fresh map readback is checked before nonallocating publication. All data
initialization includes stale existing EOF slack, zero gap and formerly free
nonzero physical bytes. Native DATA allocated/logical/initialized sizes, SI
and FN timestamps and duplicate I30 size fields updated exactly; signed
mapping pairs canonical with old physical prefix preserved.

Plan `[dirty, N data blocks, volume Bitmap, target FILE, parent I30 FILE]`,
N=5..12, max16 blocks. Existing reserved private journal is 64×4096, format
unchanged; at most 2+32 payload/header slots in this operation. Recovery
workspace explicitly enlarged from 64 to 128 KiB **heap** (Rust/C checked
bounds), no 128 KiB stack allocation. Original 64 KiB legacy bound retained
in static assertion. Both metadata and allocated physical blocks are checked
against journal/boot/MFT exclusion ranges. The old cluster count is derived
from the exact logged old target FILE during recovery. No untrusted count
can designate arbitrary target blocks.

Forward durability: PREPARED, dirty, all N initialized data blocks, flush,
reserve all new native bits in one bitmap block, flush, publish target mapping
and parent duplicate metadata, flush, COMMITTED, clear dirty/CLEAN. Undo
restores exact old target/parent mapping before releasing newly reserved
bits, then restores every original physical data block including formerly
free stale bytes; exact old overlay audited before replay. No optimistic
removal of flushes. Live writes use existing serial ordering; batched-log
workspace protocol also covered by model. This is not a native NTFS `$LogFile`
transaction and not yet a production driver. In this stage ordinary overwrite
inside the larger initialized mapping and same-size no-op work; additional
large-map size changes/free remain explicit unsupported until separate
verified lifecycle kinds. Existing small-file ceiling tests now check the
new explicit 12-cluster ceiling, not the historical 4-cluster maximum.

## Evidence

99 runnable combined Rust tests passing, two prior ignored. Includes bulk
5/8/12 serial and batched before/after/torn write/barrier cuts, repeated undo
allocation-order invariants, invalid header ranges, signed fragmented prefix
and contiguous suffix mapping encoding. Full fresh actual guest suite PASS:
1→5 far-offset pwrite, 2→8 ftruncate, 3→8 O_APPEND, fragmented 4→12 far-offset
pwrite, and 1→12 plus ordinary in-place cross-cluster overwrite. Original
physical prefix and live inode/cache retained; independent exact raw runlist,
all physical initialized/slack bytes, native multi-bit allocation delta,
owner, SI/FN/I30, ntfscat, ntfsfix -n, stock native statfs and Rust/stock remount.
The selected free blocks were seeded with nonzero physical data before each
operation and overwritten/zero-initialized exactly as required.

26 actual live failure points: all 16 target writes in the 4→12 case and
PREPARED/commit/dirty-clear/CLEAN, plus 1→5,2→8,3→8 boundary failures. One
interrupted rollback and actual mixed old/new sectors across all 16 physical
blocks recovered whole-volume exactly outside reserved journal bytes. 14
preflight/pending owner aliases, false bitmap bit or CRC-valid dishonest
new log blocks refused SHA-identically. No host mounts/modules/devices/real
user file changes, only disposable regular image copies inside isolated QEMU.
Native interop verification is not Windows certification.

Run: `RNTFS_CPUSET=8-9 python3 scripts/bulk-test.py` with locally valid CPU
affinity. See `results/bulk-growth-checks.txt` and `results/bulk-model-tests.txt`.

Follow-up: kinds 47/48 implement positive resize within already allocated large capacity, real tail release, and full zero truncate under their strict bitmap geometry proof. See [LARGE_LIFECYCLE.md](LARGE_LIFECYCLE.md).
