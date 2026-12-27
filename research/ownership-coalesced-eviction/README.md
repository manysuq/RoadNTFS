# Coalesce bounded scratch repayment into a two-page durable write

This is an isolated alternative to returning every occupied scratch slot in a separate transaction (#30). It does not change the original #28 native data layout or on-medium H/D/C. It handles a small (one- or two-page) buffered operation in a single enrolled, initialized 16 MiB target with its preassigned 256 KiB scratch file. It does not implement a general allocator, attribute lists, mixed S/F, or cross-file atomicity.

The strategy keeps two *previously unused* scratch entries available after each small user decision. When the nominal map would exhaust that headroom or not fit both native FILE records, try including the lowest 1..8 already-owned VCNs which are not part of this write. These VCNs have their old durable value on reserve pages. Stage a verified copy back to their original physical target locations, alongside actual user bytes in other exclusively prior-scratch locations. The prior target therefore stays byte-identical up to publication. The returning slots **cannot** become a staging target in the same decision. The existing per-page CRC table changes only for the actual user's bytes. Check the real two native FILEs and their generation/ownership at planning and ordinary publication. Read copied bytes from the selected durable physical page and verify its current CRC, never from a potentially newer dirty folio.

On the first valid combination, submit exactly one existing DATA-plus-D operation, including the user changes. No hidden or speculative extra checkpoint. Admission is not a successful write: no candidate has modified the volume. A normal invalid input, IO error, or failed common publication is not retried as a capacity event. If the bounded selection cannot accommodate the user's request, the old separately prevalidated maintenance route is still available; it remains a separate real D when used. Larger (>2-page) user operations retain the old handling. Both native run-count bound (this writer, **not an NTFS limit**) and native byte capacity still apply.

## Ordinary admission evidence

See [complete normal results](ordinary-admission.json). The same real independent Rust native-record planner verified the entire two-file postimages of **every** accepted transaction. An independent physical-contents oracle checked that no staging writes touch still-selected target data, and that selected target contents equal the requested edits at each publication. Five traces of 96 two-page requests each all fit with one D per user request and no separate maintenance decision, in this model. Additional 4 KiB copies: same pair **0**, hot‑16 **0**, forward **130**, uniform **172**, mixed **23**. At most two extra pages per ACK in these five test traces; the implemented choice bound is eight. This is not a latency or crash result. For sequential writes the independent sliding-scratch strategy can be much more efficient; for arbitrary writes a native F data journal may be cheaper.

The normal guest harness runs against freshly generated regular images, checks both complete native files and physical owner regions, full H/D/C maps/epochs, native FILE generations, all bystander bytes and bitmap, then uses stock ntfs3 read-only on the result. No external device accepted. No new fault qualification.

    python3 research/ownership-coalesced-eviction/ordinary_model.py
    python3 research/ownership-coalesced-eviction/coalesced_normal.py scattered
    python3 research/ownership-coalesced-eviction/coalesced_normal.py forward

The model needs POOL_RECORD_BIN and (optionally) POOL_PLAN_LOADER for the real pool-record verifier. The QEMU tests require POOL_TIMING_LOCK and pinned build environment as in #30.

The separate `file_pressure_bench.py` workload is 27 exact 8 KiB O_DSYNC calls on one FD plus fsync after each, with 23 distinct pairs and four revisits/new locations. It uses a pinned, independently normal-qualified private `COMPACT_JOINT_REF` and full `COMPACT_JOINT_SHA` to compare the joint S/F router, this fixed S policy and stock ntfs3 in a single 3x3 Latin timing cohort. It records all 27 call durations, median/nearest-rank p95 separately per trial, device byte/flush counters and final close/unmount. No DONTNEED/read/validation lies inside timed operations. Each driver must produce identical user contents and its own exact reserve; both S-based arms must additionally agree on both real FILE postimages and highest complete H/D/C. A non-admitting variant must not be assigned a timing for an incomplete trace.

**Real ordinary kernel result, 24 moving distant pairs (one 8 KiB fsync each) across two sessions:** 24 user ACKs, exactly 24 durable D, zero separate maintenance D. Seventeen user decisions included 33 extra existing pages (132 KiB) in total. The former reset-all implementation used 27 D and 42 extra pages on the same pattern. Both raw native FILE records/epochs, native and physical target/scratch contents, checksums, unrelated bytes and allocation bitmap matched independently; fresh stock ntfs3 read both full files. Reduced copies/decisions on this trace do not establish lower latency. No new power-failure or general production qualification.

## Same 27 O_DSYNC writes: combined S, automatic S/F, native ntfs3

All nine disposable QEMU trials completed the same 27 × 8192-byte O_DSYNC pwrite + fsync on one fd, with the same offsets, payload, and the same final logical target SHA-256. No cache-drop or read is in the timer. Total includes clean unmount; both complete native files, actual FILE postimages for the two research arms, the compact leases and native allocation bitmap were independently checked afterwards. Each p95 comes from the nearest-rank 26th of the 27 individually observed ACK latencies **in that trial**. These are comparative TCG measurements, not hardware performance.

| Median across three Latin rounds | Combined S (#35) | Mixed S/F (#34 @ 36bcd14) | ntfs3 |
|---|---:|---:|---:|
| Write through drain | 248.43 ms | 305.22 ms | 59.42 ms |
| Per-write p50 | 7.21 ms | 8.75 ms | 1.07 ms |
| Per-write p95 | 14.64 ms | 19.68 ms | 4.03 ms |
| Device writes incl. drain | 576 KiB | 784 KiB | 408–432 KiB |
| Device flushes incl. drain | 60 | 86 | 55 |

Combined S made 27 decisions with 24 extra preservation pages (96 KiB); automatic mixed chose 15 S, 8 F, 4 S. Across matched rounds combined/mixed elapsed was 0.867, 0.744, 0.814 (median 0.814×); combined/native 4.401, 3.083, 4.685 (median 4.401×). The 13–26% advantage over this gated F implementation does not displace a necessary fallback for unsupported geometries. Nor do the near-native flush counts imply near-native write latency. Private formats and final reserve bytes are policy-specific and were validated against their respective truth. [Full per-ACK and cold-mount observations](pressure27-latin.json).

A separate ordinary 40×8 KiB forward test produced exactly 40 decisions, 9 coalesced ACKs with 18 additional preserved pages, zero separate maintenance D, and both complete native files matched. The earlier 24-scattered test remains a different workload.

### Reusable bounded candidate interface

`coalesced_plan.h:ce_plan_bounded(prior, sorted_user_vcns, n, min_extra, max_extra, headroom, native_fit, ctx, plan)` does no IO and does not receive user bytes. It returns 0 (proposal), 1 (this finite candidate set does not fit), or a negative error (propagate; do not silently try F). The callback may return 1 only for actual candidate native room/placement limits; unknown ENOSPC remains a negative error. `min_extra=0` considers the ordinary zero-copy S first. The qualified profile is 1–2 user pages, headroom 2, max_extra 8. On success `plan.edit[0..n]` is the complete sorted write set, `keep[0..n_keep]` is the durable predecessor subset to preserve, and `next` is the full proposed reciprocal ownership. The caller must bind prior state and generation, revalidate all live preconditions and submit under appropriate serialization. A proposal is not permission to write or a reusable lease across unrelated calls.

The header compiled as ordinary host C was checked against an independent policy and full native FILE formation on 945 normal candidate proposals over forward, shared file-pressure, repeated and scattered traces, policy limits 0/2/8, including 233 clean capacity outcomes. Every admitted full bitmap, keep/edit order and remaining headroom matched. Earlier guest timing applies to the equivalent policy before this extraction, not a new speedup.
