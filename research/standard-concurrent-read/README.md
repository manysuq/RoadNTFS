# Exact same-page-set concurrent random read diagnostic, existing module only

Motivation: previous single-phase profile showed ~95% cold random single-read wall in submit/wait and allocator <0.5%, global mount write_lock held over I/O. Use unchanged signed measurement-only module6d75cbe926be4d1eb4c74bf92718086e9e80208c9904df746e9d8642dd5b1b4d and native ntfs3, exact same unique 256×4KiB random set `(17+31*i)%4096`, same fixture per trial, 1/2/4 persistent pthread workers with own O_RDONLY/fadvise RANDOM fd, barrier start/final wall; no thread creation in timing, same two-vCPU TCG, cold then warm phase exact every byte. No writes or flushes at mount/app; cold exactly2048 sectors, warm zero; full raw image unchanged and independent native readbacks. Aggregate process CPU, worker CPU and request latency plus same module single-path phase sums. Aggregate lock wait can exceed elapsed wall because multiple threads wait concurrently, label accordingly. Diagnostic profiling overhead, no production speed claims.

First smoke4/4 exact: sparse 1→4 workers Road cold87.40→83.69ms, ntfs3 63.25→25.90; Road aggregate mount lock wait0.069→221.728ms, p50 request0.288→1.191ms. Full 36 matched 1/2/4 both densities three trials ongoing. If confirms, consider explicit mutually exclusive publisher/reader lease with complete source-level lock-order, lifecycle and read error/ACK proof, independently scoped from original baseline; do not simply unlock mount mutex around I/O. No real device, PC, E2, main, default or strict/recovery claim.

## Actual matched diagnostic conclusion

40/40 complete actual cases (4 smoke +36 matched, both densities, 1/2/4 workers, three trials each mode). Exact same unique page set, same 2048 cold sectors, warm zero, every read byte checked, whole raw image unchanged and native readbacks; zero write/flush, no new DATA ACK. Median elapsed ms for cold 1MiB:

| density | workers | Road cold | ntfs3 cold | Road CPU | ntfs3 CPU | Road aggregate mount-lock wait | Road p50 call | ntfs3 p50 call |
|--|--:|--:|--:|--:|--:|--:|--:|--:|
| sparse |1|71.007|59.854|14.865|14.237|0.059|0.234|0.212|
| sparse |2|70.284|30.993|26.941|15.621|61.528|0.489|0.208|
| sparse |4|77.456|32.286|28.654|22.062|216.573|1.074|0.262|
| dense |1|68.777|49.677|17.111|11.615|0.074|0.233|0.174|
| dense |2|71.494|30.703|27.166|13.974|63.055|0.500|0.203|
| dense |4|80.698|26.533|31.874|21.388|219.027|1.138|0.280|

Road submit/wait aggregates ~56.62–66.56ms as expected for serialized individual waits; warm wall ~1.4–2.2ms Road, stock~1.57–2.75. Scope: measurement-only profile overhead, same two-vCPU TCG, not extrapolated to hardware. Strong evidence main bottleneck with parallel callers is lock held across actual I/O, not allocation. Next separate explicit reader lease gated against actual typed admission, checked publish, fsync final status and shutdown, with complete source proof before actual synthetic mixed read/write+EIO. Do not acquire exclusive lease while holding mount mutex or acquire arbitrary file folio locks while writer gate held. Preserve map/inode identity, exact postvalidation and error latch before release, existing checked completion+flush, prior ACK vs failed. No default, E2, real disks, PC, strict/recovery claim.

Raw archive libfile_fde3_f-d675406443188191aaf936e4164abccd_7fcb90b2e6a8819190102869daee5a3b SHA0ead79e6a2e409a0bc03a823f6fb2ba038063a84618bebd63c0d06cd7ed92386; results SHA6d7b89f10b1849ee900236639a135a94040e534c304e6a796caae60715c5a22f. Both runs complete, no exclusions.
