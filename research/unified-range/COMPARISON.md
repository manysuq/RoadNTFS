# What the night experiments establish

**S** transfers physical ownership of modified pages to the native user file using a pre-reserved complement. **F** retains the file's actual native mapping and commits the user pages via a data WAL. Both are kernel experiments over disposable NTFS images, not a released writable driver. The evidence below is from independent, incompatible lab formats. Do not mount an image produced by one on the assumption that another can replay it.

## Comparable measurements

All times below are paired ratios to stock Linux ntfs3 in a QEMU/TCG guest. A ratio above one is slower. There is no physical-device claim, and the two experiments below answer different questions.

One 16 MiB target; **16 fsyncs, two separated 4 KiB dirty pages per fsync**, with final native drain (128 KiB of user payload):

| experiment | warm elapsed, paired median | device writes | device flushes |
| --- | ---: | ---: | ---: |
| [#20, compact per-epoch decision](https://github.com/manysuq/RoadNTFS/pull/20) | 3.92× | 960 KiB | 160 |
| [#21, one native Dirty guard per session](https://github.com/manysuq/RoadNTFS/pull/21) | 2.38× | 416 KiB | 52 |
| [#23, supersede intermediate native HOME](https://github.com/manysuq/RoadNTFS/pull/23) | 1.98× | 304 KiB | 38 |
| stock ntfs3 | 1× | 256 KiB | 17 |

Per-branch timings used three separate paired trials, not a direct A/B race between branches. The physical counter reductions are reproducible; don't divide these median ratios to promise a fixed percentage speedup. #23's cold mount/open is **1063 vs 60 ms**, reading 16.27 MiB vs 224 KiB. Mount through final drain is **8.88×** native paired median. There is no all-workload parity. See #23's `research/ownership-super/RESULTS.md` and raw JSON.

[This unified branch](fair-results.json): **64 fsyncs, one aligned contiguous 16 KiB overwrite per fsync**, warm through complete unmount (1 MiB user payload). In rotating-order pairs, S = **5.89×** native, F = **7.53×**, with 640/576/65 flushes and 4352/5888/1536 KiB writes for S/F/ntfs3 respectively. This is the conservative v6 path *before* a warm F guard lease; these are not #23's results. Ordinary native interoperability and functional S↔F transitions are distinct from achieving adequate speed.

## What should be joined, and what cannot yet be joined blindly

1. **One selector for the whole volume, not independent S and F logs.** [#18](https://github.com/manysuq/RoadNTFS/pull/18) supplies mixed history; [#19](https://github.com/manysuq/RoadNTFS/pull/19) derives actual fixed physical homes from both native FILE records after a non-uniform S. This branch's terminal F stores enough information to survive retirement of every older S bank. Same-mount admission drains dirty and pending S before F; current automatic fallback is about native representability, not predicting the fastest I/O. Distinguish an unsupported *candidate* from an earlier writeback or owner error.
2. **Bring the session checkpoint identity into the combined format before inheriting #23 latency claims.** #23 can distinguish the latest user-visible S mapping from lagging native HOME; the mixed v6 F must not write new data to stale native homes. Drain and re-open both FILE records before the first F, bind its owner/view to the selected checkpoint, then verify F→S again. Warm guard reuse in this branch does not by itself integrate #23's S or change its visibility model.
3. **Reservation size determines admission, not merely footprint.** [#24](https://github.com/manysuq/RoadNTFS/pull/24) can represent a 16 MiB target with a real 256 KiB reciprocal reserve on the tested native layouts. It is an offline transfer/native kernel preflight, not a mixed kernel writer. A frozen example had six occupied slots, 12 target runs, 9 reserve runs. [#19](https://github.com/manysuq/RoadNTFS/pull/19) independently checked all 16,378 candidate F spans of 1–4 pages against the actual mappings. Room in *both* native FILE records or a free slot can run out before accepting a new S write. Neither the old twin mask nor epoch parity identifies compact-pool pages; the persisted decision must encode slot→VCN.
4. **Practicality gates:** no per-volume recompilation, no hard-coded single owner as a pretend general driver, a common cold/native profile, exact ordinary namespace/bitmap/contents after clean handoff, honest cold-start and warm workloads, and separately qualified recovery. The [runtime profile pilot](../unified-enrollment/README.md) removes one recompile dependency but still requires a trusted test seed. None of these research PRs should be merged as a production driver on the strength of the normal-path numbers.

## Additional matched evidence (separate arms, not pooled)

* Unmodified [generic packed DATA](../packed-baseline/README.md) vs native,
  64×16 KiB with fsync and clean unmount: 2.42× median paired elapsed
  (range 0.92–4.57); 2816/1536 KiB writes and 256/65 flush. This existing
  general path is real, but is not yet a jointly selected S/F format.
* Holding the native dirty guard across registered F calls (#22):
  4880 vs prior 5888 KiB and 450 vs 576 flush in the same 64×16 KiB
  workload. Returning F ACK before its HOME (#27) did not change those
  counts, nor did it show a consistent elapsed advantage. Do not select
  single-slot early ACK as a throughput optimization.
* Compact native S writer (#28): 16 MiB target, 256 KiB reserve (64× less
  reserve), 16×8 KiB ordinary fsyncs, paired 2.43× native incl final
  drain, 304/256 KiB written and 38/17 flush. This is **not** the 64×16 KiB
  workload above, nor a universal compact-reserve capacity guarantee.
* Strict S cold verification (#25) still reads the complete target; #26
  also validated explicit immutable read-time mode on an actual closed
  writer epoch. The full-scrub and lazy contracts must be described separately.
