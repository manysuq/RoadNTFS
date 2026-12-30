# Separate bounded synchronous read-window experiment

Parent `b4c7d17baf9590fc7bd32a57842cfe9695795893`:
[read-wave32 evidence](../standard-read-wave/README.md) proved same
16MiB seq cold sparse/dense scalar→32 medians 1100.673→117.140 /
1005.198→164.429ms, stock95.033/79.840ms, same sectors and 4096
file reads; 128 waves & 130 BIOs. Residual sparse/dense wave wall
minus process-CPU ~51/52ms, while native stock ~4/2ms. This is reason
to compare a bounded 32/64/128-page synchronous window separately,
not a new write authority or promise of parity. Random cold previous
wave submitted none, ordinary singleton path unchanged.

## Source equivalence / scope

* Only new read-only module parameter
  `standard_read_window_pages` allows 32/64/128, default 32 **within
  separately explicit read-wave flag**. Without read-wave, a value
  other than 32 refuses mount; invalid sizes refuse. Default mutable
  aops/scalar read and both original write sinks, typed write
  admission, checked completion/fence/publication unchanged.
* Same exact VFS preallocated list returned locked by readahead_folio,
  same explicit file refs and max count, group limit changes not the
  chosen logical coverage. No new speculative pages, same order, full
  independent C/Rust physical/native checks on EVERY page and exact
  affine physical span only when adjacent. No stale mapping or new
  certificate. Read-only mapping terminal checks and actual EIO latch
  unchanged. Existing single-page scalar route remains allocation-free.
* Max128 CPU-only work descriptors/refs/plan/completions in bounded heap
  workspace; use kvzalloc/kvfree (can fall back to virtual instead of
  high-order physically contiguous allocation). File folios, not
  workspace, are attached to BIO DMA. Descriptor virtual addresses are
  stable throughout all outstanding callbacks; every actual submission
  completes before freeing workspace or unlocking/putting each file
  page. Max128 <= BIO_MAX_VECS with existing static assertion. No stack
  arrays or new locks. Duplicate/monotone check up to 8128 comparisons,
  bounded, no weakening per-page validation.
* Larger synchronous wave holds existing mount writer for at most
  128 selected pages, may increase writer wait/fairness versus32; no
  new lock order or source unpin. Same previously proved
  mm/readahead.c / pagemap.h / block plug and terminal error behavior.
  Need actual concurrent disjoint read/write/refault and actual EIO
  tests of larger shape (not overlapping atomic snapshot claim).
* Same already-verified fixed normal-contract synthetic guest whole
  virtio topology, no physical devices, aliases, malicious outside
  writers, lockdep dynamic proving, hotplug/power-loss or crash claim.
  No default or production promotion. Only one measured dimension.

## Pre-guest evidence

* Shared max128 plan expanded test: **16,710** C checks UBSAN Pi arm64
  and independent cloud x86-64, all sizes1–128, max byte alignment,
  bounds, duplicates, monotone/gapped/physically disjoint coverage.
* Independent Pi/cloud exact manifest SHA-256
  `28d678b31254a5886a652c545844d610448a83c02aa5e72ec66636b32926555f`.
  Only separate vfs/standard_kernel parameter/guard/report and
  read_plan/read_wave bounded workspace/shape changes. Prior direct
  DATA source and checked fence preserved; no other mode change.

Qualify window gating, actual 128 selected-page READ errors and
concurrent read/write/readback, then compare 32/64/128 and stock same
module in matched seq (random control). Don't assume VFS actually
hands out the larger window until observed counters prove it. If
remaining CPU dominates after the window comparison, profile exact
mapping/build/waits separately before any affine-plan candidate.

## First real guest evidence and window gating

Signed Arch 7.3.8 Kbuild module SHA-256
`92cf8f6d012364f77468565639b71bad08c0f75a7452d71d1511016925d54efc`;
no new source/frame diagnostics, srw_read_locked assembly still
224-byte frame (+registers/alignment), not a whole external stack proof.
First 128-window seq smoke selected **32 waves/34 READ BIOs** for all
4096 exact pages, max128, all drained (previous window32 needed
128/130). Same 32768 cold physical sectors, warm zero, full image
unchanged, zero DATA ACK. One cold 78.902ms (process CPU62.788ms)
vs native88.913ms single smoke; no paired comparison yet.

**18/18** window admission/coherence cases across sparse/dense:
valid explicit 32/64/128 admitted with no DATA/read-wave requests;
invalid0/33/256, 128 without wave, missing fast module or mount opt-in
all rejected (EINVAL/EOPNOTSUPP as existing gates), entire image
unchanged. Four checked 512KiB direct write groups then refault
512 pages in exactly four max128 waves per density. Concurrent disjoint
child reads + writer (overlapping app intervals 64.489/77.853ms),
2560 exact read pages per density in20 max128 waves, four writer ACKs.
Additional held raw readonly opener vs closed opener with retained
cache produce one coherent write fallback and three direct batches,
raw readback exact after checked group, then 512 correct refault pages.
All actual data cases independent whole-image/native RO/Standard reopen;
no error/fallback in read waves, no new metadata changes.

**4/4** actual full 128-page multi-BIO read EIO (cold before any writer
and after one acknowledged direct group, sparse+dense). Independent
host native runs choose logical start755 crossing discontinuity at819;
exactly one selected 128-page wave with TWO physical BIOs, both drained
before terminal failure; no scalar retry/fallback, fail1, read/fsync/
next write EIO, no failed ACK. Cold complete image unchanged; prior
qualified group alone retained in after-qualification case, native RO.
No cut/recovery or overlapping-page atomicity claim.

Additional old direct/flush/read ordinary EIO regression and full
same-module matched window matrix pending. No default promotion.

## Final exact correctness and performance evidence

All **18/18** window admission/coherence above and **4/4** actual
full 128-page two-BIO read EIO passed; plus **12/12** original
ordinary read/direct write/flush EIO regression with this unchanged
writer, exact failed-group subset and prior acknowledged groups,
no false ACK or retry. Thus 34 actual correctness/control cases,
2 smoke, 32 sequence comparison rows and 8 random controls = **76/76**
verified synthetic rows. All large actual read faults submitted 128
pages in two exact spans, drained both, no marked-valid failed
wave, read+fsync+next write EIO and no extra DATA ACK. Independent
native target data range crosses enrolled extent boundary; cold
case whole image unchanged, prior acknowledged four pages only
retained in qualified case. Previous 4-page read faults and write/
flush EIO semantics still match original.

## Same-stage window32/64/128 and native stock

Four rotating quadruples per density with identical independent seed,
**same compiled module** for three wave windows, only explicit read
window parameter differs. Each mode actual 128 x 128KiB ordinary
pread of 16MiB, cold then same hot read, all requested data matched
host independent bytes and entire 128MiB unchanged. Native stock
contextual, same requested app bytes. No file write requests or
Road DATA tokens/ACK, no timing outliers excluded. Pinned TCG 2vCPU/
512MiB fixture, not a physical-device speed claim.

| Density | Window | Cold wall ms | Cold process CPU ms | Warm wall ms | Mount/open ms |
|---|---|---:|---:|---:|---:|
| sparse | 32 | 117.956 | 68.980 | 27.236 | 61.546 |
| sparse | 64 | 89.761 | 60.853 | 26.076 | 58.489 |
| sparse | 128 | 85.991 | 64.341 | 26.701 | 55.892 |
| sparse | stock | 65.993 | 64.108 | 28.836 | 29.053 |
| dense | 32 | 101.618 | 61.344 | 25.588 | 104.832 |
| dense | 64 | 98.789 | 71.940 | 26.503 | 77.039 |
| dense | 128 | 75.133 | 59.743 | 24.515 | 103.980 |
| dense | stock | 92.897 | 89.080 | 25.430 | 27.793 |

All seq candidate rows actual exactly the requested max, each
4096 logical pages and 32768 cold physical sectors, zero fallback,
fail, extra physical sectors or new DATA ACK. Actual wave/BIO rows:
32:128/130; 64:64/66; 128:32/34. Every selected wave drained. Warm
all zero sectors; all timed phases zero writes/flush. Eight random
controls (one per shape/stock in each density, not a performance
matrix): same 256 ordinary singleton 4KiB pages per wave arm,
exact 2048 physical sectors/1MiB, no wave submissions, warm zero
sectors. No claim smaller-random optimization from these controls.

* 128 wins **8/8** matched cold seq versus either 32 or 64.
  Median cold −27.1% / −26.1% sparse/dense vs32. 128 still ~30.3%
  slower than stock sparse (0/4 paired wins); dense median 19.1%
  lower than stock (3/4 paired wins, stock one 58.75ms row beats it).
  Do not characterize this as blanket parity. Mount timing not the
  window's scope and variability separate. Warm reads already hot
  generic cache path; no warm speed claim. In sparse cold, process
  CPU ~64ms same as stock; residual ~22ms synchronous wait is real
  aggregate on this fixture, not hardware/media latency.
* Keep 128 as separately qualified preferred window **only for
  this explicit synthetic read-wave opt-in**. No default parameter
  change; default original Standard scalar path still untouched,
  default explicit wave 32, no wider VFS speculative range or
  async request beyond mount writer. Broader real-device/lockdep/
  suspend/cut/strict terminal/recovery not qualified. The remaining
  independent bottlenecks are random single-page path and ordinary
  large pwrite acceptance/user-copy CPU, and read-wave residual
  mapping/build/wait. Instrument actual phases separately before
  choosing a further candidate; don't infer speed from removing
  validation or changing checked fences.

## Durable artifacts

* `results.json` 108427 bytes exact SHA-256
  `bd4e8f1f0b2abacb95c6bddb1299668774466ca8a3ac989630ffd06cf4e2d82c`.
* Raw `RoadNTFS-107-read-window-evidence.tar.zst` 149068 bytes SHA-256
  `6ffd590e598e8160dad1e3fbe412db522a379e7ebb9d461c025921c83823a434`,
  Library ID `libfile_fde3_f-729d969778f88191980cf4b48e8ed805_7fcb90b2e6a8819190102869daee5a3b`.
  Complete raw serial and per-call durations, source and signed lab
  manifests, no private device data.
