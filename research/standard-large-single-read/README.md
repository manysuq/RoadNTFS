# Optional one-folio read bypass and exact direct demand read

Derived from grouped read c443aab with exact base manifest. `standard_large_single_read=0` default; mode 1 only skips a wave allocation/extra fallback lock when pinned VFS `readahead_count(rac)<=1` (it counts actual base pages, not folios). Mode 2 uses exact direct single 4KiB BIO for demand / single selected folio; not used for partially copied write_begin/write_end or general file shapes. Explicit grouped large-folio NORMAL lab required; no new write authority, no strict/mediated scope, no new metadata or recovery claim. Real devices/dirty-before-WB VM split still unqualified. No default promotion.

Mode 1 same original scalar fill; existing owner lock through return. Mode 2 retains precisely the extracted grouped identity gate (no dropped checks), slf_bound and clean non-WB/uptodate state, C native/typed Rust/direct parser mapping equality for *each* single 4K. Bdev shape and checked byte bounds, one preallocated complete BIO, no extra range/read-ahead; fallback exact scalar only before submit, no fallback on actual EIO. Synchronous submit wait retains mapping/locked folio and mount write_lock, no async callback/lifetime. Error goes through existing terminal observability and mapping latch. Successful completion rechecks owner bounds/state then publishes uptodate, exactly one unlock by original caller. Shared grouped wave unchanged; no writeback or owner/dirty tracking changes. New counters distinguish bypass/request/submitted/fallback/fail. Pinned kernel [pagemap.h](https://raw.githubusercontent.com/gregkh/linux/v7.3.8/include/linux/pagemap.h) and existing normal read lifetime proof.

Signed exact Kbuild, stage manifest 8653f4255e5604f778f0838d94d6fafc94ac06ba057e3ce566164d0444dad9da (Pi/cloud), module 133be3e964ab72aee45b93b49d90f54be13cab3b5045f95d8faa1644eed500c2. Known original warnings only and no new stack-frame error.

## Verified results

78/78 rows: 4 smoke, 40 paired reads (3 repeats each random density/variant, 2 repeats seq), 4 actual single read EIO (before and after qualification each density), 30 writer/admission/short-copy/disjoint dirty/raw-cache/reopen regression. Successful checked DATA ACK total 22. Actual fault: one preceding independent exact 4KiB demand read, one faulted single direct BIO; latch rejects subsequent fsync/write, retry does not submit more BIO, only preceding acknowledged 16 DATA pages may differ; raw and native read-only independent verification. Each matched read row whole image unchanged, zero DATA ACK; no failed-epoch durability assertion.

Cold random **256 x 4KiB = 1MiB**, 3 repeated matched seeds with same requested calls, same-source group16/bypass16/direct16, old wave reference earlier module. Median ms (CPU in parentheses):

| density | old wave | group16 | bypass16 | direct16 |
|---|---:|---:|---:|---:|
| sparse | 67.25 (14.40) | 89.92 (23.78) | 68.03 (14.32) | 66.35 (13.76) |
| dense | 75.90 (16.31) | 87.60 (24.31) | 77.30 (17.09) | 70.03 (13.15) |

All random group16 rows fall back 256 pages; mode1 bypasses exactly 256 and no wave, retains scalar; mode2 exact 256 direct BIO, no fallback, no fail. CPU reduction confirms avoidable one-page wave overhead. Mode2 modest improvement beyond bypass in this lab, no universal parity with ntfs3. Sequential cold **16MiB** 2 repeated pairs sparse old/group16/bypass/direct 81.71/70.50/72.46/68.74ms, dense 84.71/73.35/78.12/86.22. In ALL sequential mode1/mode2 rows single path counters zero, identical group wave, so observed dense variance not causal evidence of single-path regression. Warm same open read and exact bytes, all logs retained.

results.json sha256 764ea984bc0a068516402789307a075bf2d882a4cf20c169a728d77b8eadade8. Raw archive large-single-evidence.tar.zst sha256 01356d9c3289b308e2359c5b1b73c1772aabcdcf7e6d3c4082a3d35092efd264, Library ID libfile_fde3_f-565963b9fbec819199c90ba256ad04ff_7fcb90b2e6a8819190102869daee5a3b. No new writer speed claim, source/checked fence unchanged.
