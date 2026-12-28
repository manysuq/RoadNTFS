# S-only borrowed writeback source, one CRC pass

An isolated opt-in experiment using the exact ordinary #52 completion wave
as control. Not a generic filesystem mode or production exporter. No power-loss,
real media, host-module loading, or interrupted-write qualification.

## Ownership contract

The S source was copied into a separate immutable mount-owned staging tail
when the dirty folio was selected under lock. The tail was then hashed by
page, copied a second time into the coherent destination block cache, and
hashed again as a whole after DATA completion. The unchanged generic
kernel pwrite/pagecache path is not a credible sole explanation of measured
end-to-end slowness; its elapsed time is noisy under TCG. Attack the extra
memory and passes instead.

This exact restricted S profile already prevents all other mutable mappings:
mmap and splice are refused; direct/asynchronous IO and namespace/resize
operations are absent. One admitted inode stays pinned. Existing
`typed_buffered_write_iter` releases the mount writer lock before generic
write, and `rntfs_buffered_write_begin` waits for WB under the folio lock
before changing bytes. The current writeback iterator takes a ref and sets
writeback while the folio is still locked; it releases the lock, not the
reference/writeback bit, until DATA completion, fence, durable decision,
and in-memory selection have finished.

The new opt-in source reuses that precise lifetime. No file folio is
re-locked during source CRC/copy: a competing writer may be holding its
lock while waiting on this WB. Refill refuses an inconsistent writeback
source; mount/commit check the exact owner, logical order, folio mapping,
writeback, uptodateness and dirty state. Require the extent completion
wave and refuse other combinations. `m->input` is explicitly NULL for
borrowed members; no pointer is formed into the absent flexible tail.
DATA is still copied from each pinned folio into separately referenced,
locked coherent destination buffers; all BIO completion and both fences
are unchanged. Destination cache consistency is not traded away. The
borrowed source never persists after batch release; pending HOME uses
metadata/CRC work only. This proof depends on the restricted S access and
locking contract, not simply on holding a page reference. A future mmap,
truncate, direct/splice writer or different writeback design must revisit
it before enabling this source.

For the whole payload CRC, finalized IEEE CRC32(A || page) equals the
linear zero-4096-byte shift of CRC32(A) XOR CRC32(page). Precompute the
shift from the 32 basis vectors using the existing kernel CRC routine
and a zero page. The 4x256 u32 table combines page CRCs while each page
is mapped; the exact per-page and aggregate wire CRCs survive. The old
cold verifier still reads selected native DATA to check the payload CRC
and full-vector digest independently. `crc_oracle.py` independently
tests every prefix of pseudorandom chains of 1, 2, 3, 7, 32, 256, and 2048
pages against incremental binascii.crc32 (2349 pages).

Consequences, when a real 2048-page bound is selected: private DATA
staging **8,388,608 bytes -> zero**, with a 4096-byte table in the batch
header. For the 16-MiB overwrite, remove one 16-MiB private staging copy
and one additional full payload CRC pass. The first user-to-pagecache
copy, exact per-page CRC, destination buffer copy, native ownership audit,
native timestamp reconstruction, barriers and I/O bytes remain.
Not a zero-copy disk transfer. The prior source remains default; no
substitution in generic/WAL paths.

## Matched uninstrumented ordinary series

Same single module, extent wave enabled in both S modes, no diagnostic
phase timers. Three rotated orders of S8wave / S8borrow / stock per
layout and fsync pattern, 36 timed ordinary QEMU boots, exactly the
two real native fragmented 16-MiB target / 8-MiB reserve layouts of
#52. One MFT group (shape 0) versus two (shape 1), actual 3 target and
2 reserve native extent runs. Each starts from identical image bytes
per layout; same guest binary and 128 × 128 KiB buffered writes.
The observed mount marker confirms full staging allocation in the
control and zero payload staging in every borrowed run.

| Native layout / workload | Mode | Warm total ms | Sum fsync ms | Mount/open ms | Write KiB / flushes |
|---|---|---:|---:|---:|---:|
| 0 / once | S8wave | 297.18 | 138.91 | 328.29 | 16444 / 10 |
| | S8borrow | 301.68 | 170.70 | 296.38 | 16444 / 10 |
| | ntfs3 | 153.54 | 32.08 | 38.25 | 16392 / 2 |
| 0 / per MiB | S8wave | 305.24 | 154.96 | 331.48 | 16556 / 38 |
| | S8borrow | 294.05 | 126.11 | 298.78 | 16556 / 38 |
| | ntfs3 | 207.90 | 67.62 | 41.77 | 16512 / 17 |
| 1 / once | S8wave | 299.81 | 139.81 | 339.07 | 16448 / 10 |
| | S8borrow | 263.49 | 110.64 | 318.45 | 16448 / 10 |
| | ntfs3 | 157.56 | 32.40 | 39.25 | 16392 / 2 |
| 1 / per MiB | S8wave | 338.89 | 175.74 | 374.70 | 16560 / 38 |
| | S8borrow | 357.41 | 158.01 | 330.43 | 16560 / 38 |
| | ntfs3 | 204.54 | 54.67 | 38.94 | 16512 / 17 |

Paired borrowed/control fsync ratios:
- Shape 0, once: 0.813, 1.229, 2.153.
- Shape 0, per MiB: 0.872, 0.805, 0.829.
- Shape 1, once: 2.543, 0.691, 0.811.
- Shape 1, per MiB: 1.031, 0.563, 1.030.

7/12 pairs improved fsync and 7/12 warm totals improved. Median
mount/open fell in all four groups, compatible with less allocation,
but this is elapsed time, not controlled CPU profiling. Full warm
elapsed and fsync remain variable; no robust universal speedup or
near-ntfs3 claim. The actual eliminated allocation and memory passes
are the defensible architectural improvements. Written bytes/flush
counts unchanged within each pair. The candidate adds only a semantic
selection/range witness, not more per-page timing probes.

All 4608 pwrite / 306 fsync calls passed. Independently verified native
complete target and old reserve bytes, their exact runlists, live/native
mtime and ctime, unrelated SI fields, allocation bitmap, and all four
fragmentation anchor/alias bystanders. Eight stock read-only full
native readbacks plus four default-source RoadNTFS clean reopens
verified content and clocks on nonzero-generation output; each 128-MiB
image was byte-for-byte identical after the clean no-edit reopen.
The latter independently recomputed the native payload and vector
CRCs without the new composition or source path.

[Raw ordinary matched runs](matched-ordinary.json).

## Normal same-page rewrite contention and partial writes

Because ordinary fsync excludes concurrent pwrite with inode_lock,
use ordinary Linux `sync_file_range(SYNC_FILE_RANGE_WRITE)` in a separate
thread while the sole normal writer overwrites the same 8-MiB region.
No kernel scheduling hooks or failure injection. Six rounds each
prepare a new full-page version, start a normal writeback call, overwrite
the region with another deterministic whole-page version, join and fsync.
Then two separate short unaligned writes to a previously untouched page
at VCN 3000, each followed by fsync, exercise old suffix/prefix preservation
and single-page CRC composition.

Both native layouts passed the 770 pwrite, 8 fsync, 6 sync_file_range
calls per fixture, plus ordinary close/unmount. Both recorded **6**
observations of a WB bit already set when the next writer entered
write_begin, with actual differing selected windows (shape 0:
second publication from VCN 480 for 1568 pages; shape 1: VCN 320 for
1728 pages). This is observed normal contention, not proof of all
possible schedules; the wait count does not measure duration.

Each image's full final file matched the independent deterministic byte
oracle, including unchanged old bytes around the two short writes.
Replay the actual logical exchange windows independently into the
original physical owner lists to match both exact final native runlists.
For the concurrent old reservation, each physical page must match an
entire legitimate historical version of its last assigned logical VCN,
or its exact initial bytes if never assigned. This is intentionally a
set-valued oracle rather than guessing which version won each concurrent
snapshot. Native SI clocks and unrelated SI, bitmap and neighbors
matched. Both images received independent stock full readback and
ordinary default-source RoadNTFS clean reopen with independently
checked wire CRCs and exact unchanged image afterward.

[Concurrent witnesses](concurrent.json). Total ordinary evidence
38 timed/functional guest workloads, 6148 pwrite, 322 fsync, 12
sync_file_range, 10 independent stock readback, 6 clean no-edit RoadNTFS
reopen. No claim beyond these ordinary positive controls.

    python3 research/s-borrow-folios/crc_oracle.py
    python3 research/s-borrow-folios/borrow.py --out /absolute/new/build/s-borrow
    make -C "$RK_SWAP_MODULES/build" M=/absolute/new/build/s-borrow RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" modules
    python3 research/s-wide-epoch/matrix.py --s-module /absolute/new/build/s-borrow/rust_ntfs.ko --ordinary-wave --borrow-compare --fragment-profile 1
    python3 research/s-wide-epoch/matrix.py --s-module /absolute/new/build/s-borrow/rust_ntfs.ko --ordinary-wave --borrow-compare --fragment-profile 0 --same-mft-group
    python3 research/s-borrow-folios/concurrent.py --s-module /absolute/new/build/s-borrow/rust_ntfs.ko --fragment-profile 1
    python3 research/s-borrow-folios/concurrent.py --s-module /absolute/new/build/s-borrow/rust_ntfs.ko --fragment-profile 0
