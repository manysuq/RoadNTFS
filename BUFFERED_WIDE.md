# Explicit ordinary pagecache wide writeback and cold full-overwrite policy

Isolated branch from streaming baseline `ac00d6a`, independently verified prior
buffered32 core `21c8a43`. This is not a host installation or an unrestricted
NTFS writer. Fixed allocated ordinary DATA overwrite only; no size change,
resident write, compressed mutation, mmap/direct/splice write or metadata
mutation. `experimental_redo_buffered` governs ordinary acceptance with the
existing strict policy unchanged when disabled. Every successful fsync/O_DSYNC
still waits for the relevant durable postimage certificate; unaccepted/volatile
unfenced data may be lost, while durable writeback units are complete old/new.
Final clean native handoff requires all HOME writes and durable retirement.

New explicit options:
- `experimental_redo_buffered_full_page`: no old read for locked clean cold
  aligned full 4 KiB folio; mark dirty/up-to-date only after actual full copy.
  A short copy preserves user prefix and refills **only** original suffix from
  latest durable overlay/HOME; no accepted bytes or dirty/up-to-date state if
  refill fails. Portability flush_dcache_folio; impossible structure latches.
- `experimental_redo_buffered_wide`: bounded 128 pages/512 KiB per epoch,
  or `experimental_redo_buffered_max`: 256 pages/1 MiB. Mutually exclusive.
  Exact independently mapped <=8 members, each <=32 pages; separate mount
  workspace, immutable copied postimages and retained folio references through
  durable certificate, wait-before-reuse on full payload pool. Existing
  packed-v1 format, payload-before-marker stable ordering, cache/owner/mapping
  and EOF slack checks unchanged. Default cap32 remains.

Exact module identities:
- normal `67d8099891f06b53e28b129f8f3f3cae1a1149d5a8705f9cf02dcba49cf1b84a`
  `tmp/binaries/buffered-wide-normal.ko`; clean Kbuild.
- test-only delayed `b455201ea8829c7bad97c290ecc464a4820f12dc6f47c922ae37e599a20a8a3e`
  `tmp/binaries/buffered-wide-delay-test-only.ko`; not a performance binary.
- old strict v1 reader `231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632`.

Actual normal `tmp/redo-buffered-wide-normal-suite-vmwrp9e5`: options/share
mismatch refusal, short guard-page pwrite returned **2048** and short_fix=1;
old suffix exact, later full page native exact. Separate targeted suffix READ
EIO before acceptance: pwrite EIO, exact failed READ sector 72616 then
successful old full-page refill, zero WRITE/FF prior to later ordinary valid
page, later fsync/native exact. Normal 128 pages/4 members and max256/8 members
one durable epoch each, full_new128/256 and fill_reads0.

Delayed `tmp/redo-buffered-wide-delayed-suite-f917btrd`: cut raw HOME old,
exact cert/payload/mapping/CRC; 128 payload+cert sectors [1032,8], max
[2064,8], both two successful flushes. Actual full pool and WB capacity wait:
wide [1032,8,1032,8,2048,8,1032,8] with eight successful FF; max
[2064,8,2048,8,2064,8] with six. Tail durable before pool reuse; prior HOME
new and next pending full epoch raw exact. Targeted actual HOME WRITE EIO
sector 72616 (32-block merged completion failed), actual waiting fence returns
EIO, read/write/later fences latch, all prior durable bytes and their exact
certificates retained, no late certificate. Old strict-v1 recovery+native
exact in every cut. Original logs/fixtures retained; harness only normalized
known timestamped kernel console interleaves in PASS text, then checked
actual trace and full raw state. Independent literal raw/trace verifier
`roadntfs-redo-review` commit `06bc01f`, all gates PASS. Normal byte-identical
restoration; no delay hooks in timing. Prior source32 normal and delayed
regression separately recorded in `tmp/wide-buffered32-*-regression.log`.

Remaining scope: fixed mapped data only; no arbitrary metadata/size mutation
or physical-media failure guarantee. Wider writeback limits and full-page
optimization do not remove extra log DATA copy or durability edges. Qualified
same-API cold distinct-stream comparisons are in the subsequent result note.
