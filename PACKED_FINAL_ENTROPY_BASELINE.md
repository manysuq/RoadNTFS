# Qualified high-entropy packed-final baseline (before portability hardening)

Source `01cf77a83c2185110521c6f1f85fe1d274c26c75`, normal module `317d65c51d82bf5922af660836f4090c5f9280d73c08558c53e5eeb78e6daf3e`. Guest `fe8e27bfa96fea6a36e0ca19cb84969dc33c4c18183f05401017cf939ae7a96a`; harness `c9cd7d31c694ad2c93474fc0219b6c0581d7a457b5089783cd8d88dfeefd3b0a`.

240/240 exact, unique and complete samples; CSV `tmp/packed-final-entropy-bench-suite-k9ayvt2w/matrix.csv` SHA256 `33d66d78f21b1ef4951ea9cc6d012bfcd1783a7eb1bd07723733a5cf34f8360c`; complete logs `tmp/final-entropy-qualified240.log`. Original pinned seeds d5de620a… and 3ece8099…, 1 and 32 native target runs, identical zero initialized journal anchor. Each sample verified actual file bytes via independent SplitMix64 oracle, raw/bitmap/owner mapping and native READ-ONLY handoff, final drain, module and seed hashes unchanged. Six randomized rounds, host CPU affinity 8–9, all outliers retained. No concurrent peer builds/guest/timed I/O. User-specified strict experimental fixed-allocation DATA-only scope. User payload is unique pseudo-random bytes per caller and request phase, generated before timed sections (not host-compressible repeated-byte source). Native ntfs3 comparison uses same QEMU guest/kernel/backing-file settings; regular synthetic clones only, no real devices or physical power-loss claim. Btrfs backing compression/QEMU flush behavior limits extrapolation; native does not provide our strict whole-request crash old-or-new guarantee by itself.

Workloads: `small` 8×4 KiB, `wide8` 8×16 KiB, `partial` 8×(4KiB+17) at unaligned offset (three rounded postimages), `serial` 1×128KiB. FIRST/WARM each one parallel request per caller, sustained 16 rounds + final close/unmount drain. Actual O_DSYNC pwrite + fsync + syncfs per request; pwrite return latency and total durable-call latency separately recorded. Modes identical explicit highwater except native: singleton; static queue; adaptive direct/recent backlog; adaptive+sync fusion. No test hooks.

## Medians across six complete independent runs

|Workload|Runs|Mode|First ms|Warm ms|Sustain+drain ms|Drain ms|ACK p95 ms|pwrite p95 ms|Flush IO|Sectors|Fusions|Paired / native|Wins vs native (6)|Paired / single|Paired / static|
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|small|1|single|57.256|47.055|794.996|13.755|47.307|44.164|280|3844|0|4.648|0|1.000|4.263|
|small|1|static|26.148|9.133|188.396|14.887|11.178|6.784|38|1440|0|1.110|1|0.235|1.000|
|small|1|adaptive|28.586|8.364|185.009|15.053|12.221|10.144|39|1448|0|1.083|1|0.233|0.978|
|small|1|fusedadaptive|29.332|8.352|192.729|15.627|13.200|11.990|40|1456|0|1.114|1|0.242|1.033|
|small|1|native|27.905|8.319|172.363|6.176|8.761|5.911|276|1336|0|1.000|0|0.215|0.901|
|small|32|single|57.883|48.358|796.528|14.804|47.961|44.227|280|3868|0|4.700|0|1.000|4.340|
|small|32|static|30.784|8.840|189.305|14.957|12.037|9.262|41|1464|0|1.110|0|0.231|1.000|
|small|32|adaptive|28.478|8.827|183.215|15.038|11.744|9.518|39|1448|0|1.120|1|0.219|0.981|
|small|32|fusedadaptive|28.907|8.688|192.677|15.096|15.595|12.695|40|1456|0|1.149|0|0.239|1.006|
|small|32|native|27.206|9.391|168.440|6.535|8.132|5.699|268.5|1320|0|1.000|0|0.213|0.901|
|wide8|1|single|57.649|49.677|805.152|13.878|48.435|44.828|280|8972|0|4.641|0|1.000|3.784|
|wide8|1|static|28.359|9.554|210.072|12.779|15.962|10.533|44|5192|0|1.227|0|0.264|1.000|
|wide8|1|adaptive|32.365|9.999|208.472|12.875|13.484|10.602|41|5168|0|1.223|0|0.259|1.005|
|wide8|1|fusedadaptive|32.316|9.960|209.352|18.315|13.180|11.942|38|5176|2|1.264|0|0.262|0.991|
|wide8|1|native|27.546|9.565|170.930|6.051|8.415|5.758|270|4416|0|1.000|0|0.215|0.815|
|wide8|32|single|59.743|51.417|810.833|15.151|48.781|44.813|278|9000|0|4.389|0|1.000|3.730|
|wide8|32|static|29.098|9.486|221.610|13.925|16.307|10.961|44|5192|0|1.199|0|0.268|1.000|
|wide8|32|adaptive|30.885|10.734|208.401|13.924|14.932|12.184|41|5168|0|1.110|0|0.254|0.924|
|wide8|32|fusedadaptive|32.099|9.566|219.500|18.816|15.893|14.326|40|5192|2|1.162|0|0.267|0.978|
|wide8|32|native|31.674|10.773|187.566|6.593|9.766|6.859|269.5|4424|0|1.000|0|0.228|0.834|
|partial|1|single|58.444|46.666|776.890|14.036|47.259|43.498|280|7336|0|4.490|0|1.000|3.933|
|partial|1|static|30.164|9.290|198.151|14.717|11.595|8.108|40|3944|0|1.142|0|0.254|1.000|
|partial|1|adaptive|31.534|9.130|207.277|14.812|13.332|12.030|42|3960|0|1.194|0|0.271|1.042|
|partial|1|fusedadaptive|33.467|9.921|198.748|14.449|15.001|13.232|38|4044|1.5|1.146|0|0.254|1.032|
|partial|1|native|25.708|8.649|173.536|6.091|8.247|5.668|271|3416|0|1.000|0|0.223|0.876|
|partial|32|single|55.874|51.526|771.813|14.113|46.710|42.460|279|7200|0|4.366|0|1.000|3.670|
|partial|32|static|28.312|9.086|207.623|15.184|12.530|8.595|42|3960|0|1.165|0|0.273|1.000|
|partial|32|adaptive|31.666|9.242|213.849|14.823|14.681|12.839|44|3976|0|1.229|0|0.277|1.018|
|partial|32|fusedadaptive|32.787|9.882|215.233|15.436|16.316|14.827|42|3984|1|1.219|0|0.279|1.032|
|partial|32|native|27.285|9.690|176.486|6.337|9.036|6.443|267|3416|0|1.000|0|0.229|0.858|
|serial|1|single|19.013|6.577|130.899|14.092|11.703|9.879|38|5144|0|1.987|0|1.000|0.822|
|serial|1|static|21.820|8.445|158.647|13.805|12.724|9.280|38|5144|0|2.426|0|1.216|1.000|
|serial|1|adaptive|19.843|6.605|129.912|14.067|11.978|8.694|38|5144|0|2.008|0|0.993|0.825|
|serial|1|fusedadaptive|19.680|6.571|131.817|18.355|12.586|12.145|34|5144|2|2.039|0|1.006|0.833|
|serial|1|native|15.963|4.013|64.988|6.220|4.047|3.633|49|4352|0|1.000|0|0.504|0.412|
|serial|32|single|19.369|6.562|133.804|15.108|12.340|9.702|38|5144|0|1.609|0|1.000|0.837|
|serial|32|static|21.403|8.191|161.335|14.936|15.191|11.458|38|5144|0|1.957|0|1.194|1.000|
|serial|32|adaptive|19.744|6.645|133.378|15.753|13.094|9.029|38|5144|0|1.598|0|0.983|0.823|
|serial|32|fusedadaptive|19.696|6.669|137.068|19.640|14.734|14.240|34|5144|2|1.694|0|1.046|0.862|
|serial|32|native|17.442|5.114|81.429|6.372|5.047|4.562|49|4352|0|1.000|0|0.622|0.511|

Paired ratios are medians of same-round elapsed ratios, not quotients of separate medians. ACK p95 is median of per-run p95. Sectors are guest block counters, not physical bytes. No ratio or wall-clock gain asserted for the separate later SHA until its own qualification.

## Decision

Adaptive highwater is the balanced strict candidate (small 1.083/1.120, wide8 1.223/1.110, partial 1.194/1.229, serial 2.008/1.598 paired elapsed/native at 1/32 runs). Static is better on partial in these samples (1.142/1.165) but adds artificial single-caller delay; fusion reduces a few flushes without robust elapsed advantage, increases several ACK/drain tails. Keep both explicit experiments, no universal parity claim. Adaptive projected speedup vs same strict singleton median paired ~3.6–4.6x in concurrent workloads; serial stable and still much slower than native. Actual two protocol persistence edges remain.

Portability audit identified inherited, potentially uninitialized C-to-Rust output slices in singleton and pair paths. Tested kernel includes CONFIG_INIT_STACK_ALL_ZERO=y, CONFIG_INIT_ON_ALLOC_DEFAULT_ON=y; all actual baseline samples exact. Explicit initialization is required independently of those kernel config defaults. New code and binary must be proved and timed separately (do not mix this baseline with later SHA). O_DSYNC-only matched final qualification planned to avoid conflating additional explicit fences with durable pwrite itself.
