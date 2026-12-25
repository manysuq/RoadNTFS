# Adaptive fragmented read path

Three independently prepared synthetic-image runs per revision, each three samples per workload. Same Arch 7.3.8 ntfs3 in guest, identical checked clones, CPU set 0–1, cold/warm per test. Host was busy with other isolated VMs on other cores; compare guest timings, not raw disk speed. All 9 raw samples retained in results/fragperf.

Old fixed-order-4 folios induced synchronous partial-run reads for 4KiB-fragmented files. RO now chooses the largest order aligned to interior run boundaries, allocates BIO vectors based on the checked physical-run span, submits on boundary/capacity changes, plugs async reads across disjoint runs, and flushes before synchronous sparse/EOF/compressed fallback. RW folio order remains 0; existing validated mapping bounds and asynchronous RCU lifetime unchanged.

Medians in milliseconds (full 9 samples, not median of medians):

|Workload|Old Rust|Old ntfs3|New Rust|New ntfs3|Old/new|ntfs3/new|
|---|---:|---:|---:|---:|---:|---:|
|4096-runs mmap-page-touch cold|177.230|43.138|29.051|43.724|6.10|1.51|
|4096-runs mmap-page-touch warm|4.624|5.886|5.520|5.907|0.84|1.07|
|4096-runs random4K cold|126.215|909.771|117.549|858.994|1.07|7.31|
|4096-runs random4K warm|4.565|4.714|4.428|4.549|1.03|1.03|
|4096-runs seq128K cold|312.733|33.936|28.021|32.981|11.16|1.18|
|4096-runs seq128K warm|4.758|5.452|5.192|5.298|0.92|1.02|
|81-runs mmap-page-touch cold|29.004|30.829|23.020|27.967|1.26|1.21|
|81-runs mmap-page-touch warm|5.013|6.075|6.006|5.641|0.83|0.94|
|81-runs random4K cold|832.942|813.721|252.289|256.483|3.30|1.02|
|81-runs random4K warm|4.574|4.693|4.367|4.317|1.05|0.99|
|81-runs seq128K cold|21.548|25.372|23.562|21.948|0.91|0.93|
|81-runs seq128K warm|4.480|5.557|5.148|5.053|0.87|0.98|

4096-run cold sequential: 11.16× improvement over prior driver and 1.18× stock. Cold mmap: 6.10× own, 1.51× stock. Cold random: stock/new 7.31×. 81-run cold sequential is 7% slower than native; warm cases essentially comparable. Not an overall performance claim.

Validation: 44/44 Rust tests including boundary-alignment regression, native guest RO and rw-refusal checks, complete readstress suite including fault/retry/unload and 81/1501/1601/4096-run maps, malformed maps, >32-run write refusal. All RO fixture hashes unchanged.
