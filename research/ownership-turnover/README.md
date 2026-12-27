# Reusable 256 KiB ownership reserve under normal write pressure

This is an isolated buffered-kernel experiment, not a feature enabled by default. It retains the pre-existing single enrolled target and private, native 64-page reserve. H/D/C, owner census, native FILE/bitmap checks, strict full cold DATA manifest, flush ordering and close are unchanged. Only ordinary synthetic 128 MiB regular images are accepted by the test. This branch has not received power-loss qualification; it must not be used on a user's filesystem.

## A transaction to make capacity, not a pretend successful user fsync

A valid user plan which does not fit the *actual* native capacity is distinct from an invalid prior state, an IO error or an unsupported operation. For the former only, first check whether both native FILE records would admit the requested user changes with an empty reserve. If not, stop before maintenance. Otherwise read the current **committed** logical target pages from occupied reserve slots; a dirty page in the VFS cache is a newer, unacknowledged value, not this source. Verify each against its current committed page checksum.

Using the same writer and native checked mapping, write the unchanged versions into their original physical target slots. Keep every previously selected page untouched until a **separate** durable DATA + D decision has selected these originals. The target's logical CRC table is identical before and after maintenance; the scratch file legitimately changes. Only now are the freed reserve slot numbers available. Plan the user operation again against the real new mapping, respecting the ordinary checkpoint-debt limit. Only its own later decision can acknowledge it. At no point can a just-released slot be reused inside the same publication, and no placeholder native record or deferred error is treated as an ACK. No new storage format.

## Verified ordinary executions

Two *compiled kernel* tests through buffered VFS, fsync, ordinary unmount and cold remount, then an independent stock ntfs3 read of both full files:

| Trace with two 4 KiB pages per fsync | User fsync | Durable D | Maintenance D | Copied in maintenance |
|---|---:|---:|---:|---:|
| consecutive forward pairs exhausting 64 slots | 40 | 41 | 1 | 64 pages = 256 KiB |
| two distant, moving pages reaching the 32-run native FILE bound | 24 | 27 | 3 | 42 pages = 168 KiB |

Independent host reconstruction compared both entire FILE records (including USA), both physical owner extents byte-for-byte, both winning H/C/D pairs, all logical target and scratch bytes, bitmap and every unrelated byte. This makes capacity usable again, not free. Both additional DATA and ordering barriers count in latency and traffic.

The [admission sweep](ordinary-admission.json) uses the real Rust native record parser + planner, with a host-only logical contents oracle. On 96 two-page requests each, forward admissions rose from 32/96 to 96/96; uniform from 8 to 96; mixed from 39 to 96. This cost respectively 128, 182 and 28 extra page copies and 2, 13 and 2 separate maintenance D. Repeated and hot-16 were already 96/96 and incurred no maintenance. These are counts, not real-machine performance or crash evidence. General writes, multiple arbitrary files, native Windows journal interoperability and mixed S/F are not covered. F may be cheaper when native mapping-pair capacity is the bottleneck.

The [three actual matched forward pairs](forward-3-pairs.json) use the same 40×8 KiB writes, fsync per pair and final drain. Median paired Road/native elapsed through final drain **3.82×** (3.82, 7.04, 3.54); median cold-through-drain ratio **5.21×**. Writes during measured warm work including final drain: **968 KiB vs 640 KiB**, **90 vs 41 flushes**. The 33rd user transaction that must reclaim 64 slots took median **60.7 ms** on Road versus **10.2 ms** for ordinary ACKs pooled across its three runs (native: **2.09 vs 1.61 ms**). Guest loop timers and TCG scheduling vary; these make the synchronous reclamation penalty visible, not a native-speed result. All 6 runs validated the expected target, driver-specific scratch and unchanged bitmap. Comparative alternatives include redirecting selected capacity misses to a fully qualified F path or amortizing maintenance without breaking ownership; neither is implemented by this branch.

To reproduce use the pinned private build environment and the same timing lock as every other timing process. The model also requires the bounded real Rust FILE admissions helper from the private small-pool research branch.

    python3 research/ownership-turnover/turnover_gate.py
    python3 research/ownership-turnover/turnover_normal.py forward
    python3 research/ownership-turnover/turnover_normal.py scattered
    python3 research/ownership-turnover/turnover_bench.py forward

The benchmark checks native and experimental driver bytes, including their different expected scratch data, and times both fsync and final drain. Do not compare the lower latency of a burst to a different workload.
