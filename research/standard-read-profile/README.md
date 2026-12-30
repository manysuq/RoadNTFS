# Standard read profile (pre-optimization, same synthetic contract)

This is a measurement stage, **no new transport yet**. Use only the exact
enrolled 128 MiB regular-file NTFS images in QEMU. Standard cold-fast
normal mode with unchanged full admission, write sink and fence; no
write request at all. Native stock RW noatime as an app-read comparator;
its mount metadata may differ, which is independently recorded. Expected
file bytes are copied from independent host seed/native oracle into
initrd before mounting; timed read data must exactly match all requested
bytes. Verify whole Road image unchanged, no DATA publication, source
file, reserved and bitmap independently unchanged. Report cold/warm separately,
open/mount separately, actual device read sectors and process CPU.
No crash/atomic/real-device claim.

Two workloads, fresh synthetic guests per arm/pair:
* Full 16 MiB sequential 128 x 128 KiB ordinary pread (warm second pass).
* 256 disjoint 4 KiB reads (1 MiB, deterministic stride-permutation),
  identical POSIX_FADV_RANDOM advice, warm second pass.
Three counter-rotated paired trials in sparse/dense, no cache dropping
on host, no mixing benchmarks with different data size or contract.
Timings of individual preads and whole phase, exclude byte comparison
and initial expected-data read; guest process CPU recorded separately.

## Candidate only when measured cold reads warrant it

The current Standard mutable file aops only provides read_folio, no
readahead callback. Exact [Linux 7.3.8 mm/readahead.c read_pages](https://github.com/gregkh/linux/blob/v7.3.8/mm/readahead.c)
shows a NULL readahead callback does NOT mean no speculative coverage:
generic code already loops through all VFS-selected preallocated folios
and invokes synchronous read_folio on each. Standard's
rntfs_buffered_fill_locked takes mount writer for each 4 KiB read,
typed_map guard, Rust cached parser bulk read into shared scratch,
zero-tail/copy to pagecache and uptodate mark. Thus sequential cold
reads may issue 4096 individual physical page-sized waits. Previously
RO rntfs_readahead has a disabled-on-fixture async route; do NOT use
it for this mutable mount.

Only if the profile supports the bottleneck, implement a *separate*
opt-in, synchronous bounded wave (e.g. max32 pages) for this fully
allocated fixed target in the conditional NORMAL synthetic stage.
Use a separate address_space_operations instance only on this target
and only for the extra opt-in; untouched default aops and scalar
fallback. Consume the same VFS preallocated folios, no wider speculation.
Collect refs and locked pages BEFORE the mount writer; never acquire a
file folio lock while holding it. Exact per-page C rphys and independent
Rust cached piece, validated full initialized size/identity/native
admission, monotone logical and distinct full physical intervals, no
pending mutable map/arena/overlay, no write authority. Original
rntfs_buffered_fill_locked source error guards and lock ordering remain;
require !dirty, !writeback, !uptodate and only new full file folios.
Full-page direct READ to locked/pinned file folio avoids scratch copy
using the same already implemented RO read BIO primitives (but
synchronously bound to mount writer and all completions). Old
rntfs_read_disk_bulk already directly reads whole allocated page-sized
aligned sectors in this profile. Original prior write sink and fence
are serialized by mount writer; no uncompleted raw or outside metadata
writer assumption is added. Reader must never expose an uncompleted
or failed page; retain refs/locks until all actual spans finish.
Only fallback before any read submission; on actual EIO preserve fast
observed-error, mount terminal latch, no stale uptodate, no retries
through alternate path. Distinguish RA error on already-kernel-selected
range from demanded single read. Validate actual v7.3.8 readahead_folio
ref ownership and outer block plug behavior (read_pages already starts
one, synchronous waits flush via scheduler) before implementation.

First test actual read-only-in-effect workload, same source and flags;
then only a justified candidate: cold sequence and random, warm,
actual ordinary read EIO + no-write admission, native independent
whole image, direct write + refault/reader/writer serial visibility.
No default promotion, live PC, real disk, E2 or weaker gate.

## Verified baseline results (2026-12-31 local)

26 actual synthetic rows: one initial smoke pair, then 24 matched
counter-rotated road/native rows. Exact same binary from direct stage
`07507d55544d1dd1bf73c093561887f385473bf4`, `standard_direct_folio` OFF,
no write requests, no DATA authority consumed, exact byte comparisons
of all requested data. Every Road and stock image unchanged in these
runs, independent native target/reserve/bitmap exact. No actual writes
or flushes in timed read phases. Warm phases all zero device sectors.

| Workload | Density | Road cold ms | Stock cold ms | Road warm ms | Stock warm ms | Actual cold sectors / Road fills |
|---|---|---:|---:|---:|---:|---|
| 16MiB seq | sparse | 824.933 | 65.637 | 24.807 | 26.920 | 32768 / 4096 |
| 16MiB seq | dense | 976.396 | 95.743 | 30.927 | 24.184 | 32768 / 4096 |
| 1MiB random | sparse | 75.351 | 56.592 | 1.918 | 2.173 | 2048 / 256 |
| 1MiB random | dense | 74.048 | 55.198 | 2.115 | 2.003 | 2048 / 256 |

Same sectors per arm, same phase bytes and call count. Road seq cold
process CPU median 153.280/169.386 ms vs 824.933/976.396 ms wall;
native process CPU 63.989/92.707ms. Thus wall overhead principally
per-page synchronous I/O waits, not just memory copy. Random cold
Road process CPU 17.029/14.750ms and warm identical-page reads about
2ms total, same sector count; native 11.850/11.152ms process CPU.
Median call latency alone is misleading for sequential readahead:
most preads touch cache, several pagecache-filling calls hold almost
all cold latency. Measurements above include the entire read phase;
mount/open separately Road/native 56.101/29.433ms sparse seq,
88.693/30.944ms dense seq, 57.991/30.305ms sparse random,
77.751/30.788ms dense random. All retained, no discarded samples.
Not a device-native benchmark, no broader filesystem correctness or
recovery claim.

This confirms the specific architectural target: cold sequential
per-folio waits, while keeping the same VFS read-ahead selected pages,
no new speculative range and no new write authority. Proceed with a
separate exact synchronous bounded wave, preserving original scalar
fallback before submission, actual error latching and file-page
validity. Random remains an important control (no extra data).

* Compact results JSON 35708 bytes SHA-256
  `69bf9b6da0de7f5d903afcdb1371ed82e0aa13201f577715174ac8e02f84830e`.
* Raw archive `RoadNTFS-107-read-baseline-evidence.tar.zst` 74865 bytes,
  SHA-256 `e4170460c82b38267303088115b4fa4a0bf4596688bf69e309d9887b7861d38d`,
  Library ID `libfile_fde3_f-b0260042c8b48191af7a6819ae7f04e7_7fcb90b2e6a8819190102869daee5a3b`.
  Includes all per-call timing and exact source fixture/signed manifest.
