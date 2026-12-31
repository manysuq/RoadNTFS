# Separate measurement-only single-demand-read phase profiler (not run yet)

Measured grouped16/single2 random 256×4KiB cold Road 68.665/64.303ms vs ntfs3 50.104/50.555 and native ntfs53.577/53.319, exact same 2048 sectors, warm around1.8-2.0ms. Road process CPU13.525/13.597 vs ntfs3 10.298/10.866ms; p95 .324/.299 vs .257/.252ms, max3.974/4.188 vs1.135/1.080. Need measure actual phase, not infer allocator is dominant. This stage derives verified wide d3cad49 source (the same grouped16/single2 used in current read comparison), adds default-off diagnostic flag valid mode2 only. No new I/O, authority, map checks, locking order, fallback, error or completion semantics. Counts and ktime wall durations under existing mount writer lock: entry/lock wait, identity+independent physical preflight, bio_kmalloc alone, bio_init+add and final checks, synchronous submit/wait, postvalidation+cache mark, uninit/free and error handling. Telescoping clean-path phase sum equals total. Record max allocation and max submit durations. For successful random cold require exactly 256 calls/preflights/allocs/prepared/submits and no fallback/fail, seq profile all zero, exact same seed/read/native raw unchanged and no writes/flush. Extra ktime calls are diagnostic overhead; do not compare this instrumented module as production win. Pi source manifest 3dae6144b911a5447c2bb4129dae6f218b1c275fe8cbcf09f327919edd6b5629; await current order5 timing and source/evidence commit before signed Kbuild and synthetic diagnostic. No real device, E2, main, new default.

If phase proves allocation/tail significant, separate explicit mode3 may amortize bio_kmalloc per mount under same write_lock. Pinned Linux https://raw.githubusercontent.com/gregkh/linux/v7.3.8/block/bio.c gives caller-owned bio_init paired bio_uninit after completion, submit_bio_wait synchronous and caller ref not consumed, bdev_rw_virt uses caller-owned local bio+bvec. Existing rntfs_redo_alloc_log_work and centralized cleanup demonstrate mount-owned bio allocation model, no exposed reader during cleanup. Require exact busy/lease/release/completion, no stale bio across operations, all metadata/physical checks and same submit/wait; actual synthetic EIO and normal/no-write reopen with same raw witness. Only execute if measurement supports; reject if allocation negligible. No claim until uninstrumented matched timing.

## Actual profile: reject allocator reuse as main optimization

Exact Pi/cloud manifest above, signed 7.3.8 Kbuild module SHA6d75cbe926be4d1eb4c74bf92718086e9e80208c9904df746e9d8642dd5b1b4d. No new frame error, inherited objtool warnings. 24/24 real exact no-write runs (6 smoke seq/random sparse +18 matched random two densities ×3 arms ×3 trials), whole 128MiB unchanged, no writes/flush, same read bytes; seq diagnostic counters all zero, random all256 exact telescoping counts with no fallbacks. Read phase wall aggregate median ms, sparse/dense:

| phase | sparse | dense |
|--|--:|--:|
| lock wait |0.045|0.055|
| exact preflight |1.967|2.120|
| bio_kmalloc |0.192|0.275|
| prepare |0.383|0.380|
| submit_bio_wait |56.322|58.241|
| post/mark |0.163|0.150|
| cleanup |0.148|0.131|
| total |59.091|61.388|

Individual phase medians need not sum to median total; each underlying row telescopes exactly. Submit/wait median per-run share94.97/94.87%, allocation0.326/0.447%, max allocation only0.021/0.030ms, max submit2.159/2.098ms. Diagnostic app cold wall66.619/68.709 vs ntfs3 48.194/53.266, native ntfs52.733/52.281; not uninstrumented performance evidence. Allocator reuse would save much less than 1ms at most in this measured cohort and cannot close random gap; do NOT implement mode3 based on this evidence. Exact preflight ~2ms likewise not dominant. Need separate I/O latency/concurrency analysis rather than removing checks. Existing mount counters show exact full native empty log512×4KiB always16 batches, median17.69–18.03ms (open Road57.543/98.126 vs ntfs3 29.461/29.578; dense cold wall noisy). Next test explicit 128-page coherent log read window with independent original scalar shadow and full rejection/EIO qualification, same all-byte validation, no skipping log. No default, real disk, E2 or recovery claim.

Raw archive libfile_fde3_f-9a80e98b2d3c8191b485b1df197bb998_7fcb90b2e6a8819190102869daee5a3b SHA84ddb57de5f7cce9dd4388d0708f4358f526dfde194e783624ef5c8ec111f170; results SHA0379e9b42b5a14e00f14034811728f4b10f2dfa741bef7e0f1e26eb041deb257. All runs complete, no exclusions.
