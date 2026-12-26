# Final hardened high-entropy matched qualification: 192/192 exact

Source at test `d8080ef177866d4725c062b01892d82f2f2e6caa`, module `231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632`, byte-identical normal restored after full 160 pure + 2 historical ignored and 75 actual synthetic stages, independently verified. Guest hash `fe8e27bfa96fea6a36e0ca19cb84969dc33c4c18183f05401017cf939ae7a96a`; harness `c9cd7d31c694ad2c93474fc0219b6c0581d7a457b5089783cd8d88dfeefd3b0a`. All source/module/harness/seed identities unchanged for both matrices, no test-delay binaries. All 192 rows exact independent raw/native data, owner mapping/bitmap and final drain. No competing peer writes/builds/VM during timing. Same private QEMU synthetic regular-file clones, never host mount/device or physical-hardware proof.

Six randomized rounds × two native target layouts (one contiguous run / 32 fragmented runs) × four workloads × two modes per matrix. Same old seeded data and zero exact 274-block journal anchor, same 8–9 host CPU affinity, same deterministic high-entropy bytes generated before measured intervals. Small=8 callers×4KiB; wide8=8×16KiB; partial=8×(4KiB+17) at offset B−7, three rounded full postimages; serial=one caller×128KiB. FIRST/WARM one simultaneous set of actual writes; sustained16 sets + checked writer close and unmount drain. Same original application write data and durability return (`O_DSYNC`), separate additional per-call `fsync+syncfs` vs no extra explicit fences. Native NTFS3 does not itself promise strict whole-request crash old-or-new for this fixed nonresident in-place DATA workload; RoadNTFS stronger guarantee is retained in both matrices. Btrfs compression/QEMU flush and guest-sector counters not physical SSD throughput. All outliers included.

## O_DSYNC pwrite + fsync + syncfs + final drain

96/96 unique exact, CSV `tmp/packed-final-entropy-bench-suite-4vjtdkef/matrix.csv` SHA256 `a48de050065cfda6a75d40196629201b93a79e75461ec362ad30f3c76429c1b2`, log `tmp/hardened-entropy-qualified96.log`.

|Workload|Runs|Mode|First ms|Warm ms|Sustained writes ms|Drain ms|Total ms|ACK p95 ms|pwrite p95 ms|Write IO|Flush IO|Guest sectors|Paired total/native|Paired warm/native|Paired pwrite p95/native|Wins vs native (6)|
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|small|1|adaptive|30.555|8.369|166.551|15.266|181.727|12.436|9.795|94|40|1456|1.181|0.870|1.860|0|
|small|1|native|26.706|9.361|146.221|5.739|152.077|8.089|5.307|550.5|273.5|1324|1.000|1.000|1.000|0|
|small|32|adaptive|29.965|8.121|165.035|14.441|180.329|12.212|11.341|92|39|1448|1.148|1.140|2.126|0|
|small|32|native|26.379|7.515|152.329|5.737|158.057|7.741|5.411|551|271.5|1328|1.000|1.000|1.000|0|
|wide8|1|adaptive|29.856|9.356|194.520|13.227|206.963|13.934|10.926|96.5|41|5168|1.312|0.990|1.851|0|
|wide8|1|native|26.423|9.159|153.189|6.275|161.748|8.116|5.726|555.5|267|4392|1.000|1.000|1.000|0|
|wide8|32|adaptive|29.539|10.563|200.595|14.465|215.172|16.660|11.598|192.5|43|5184|1.197|1.068|1.729|0|
|wide8|32|native|27.840|9.466|174.138|6.030|180.197|8.941|6.687|937|269|4416|1.000|1.000|1.000|0|
|partial|1|adaptive|30.466|9.934|190.022|14.399|204.374|14.365|12.160|108|43|3968|1.274|1.170|2.136|0|
|partial|1|native|25.513|9.245|158.034|5.786|163.972|8.273|5.960|558.5|272|3396|1.000|1.000|1.000|0|
|partial|32|adaptive|30.155|8.899|194.079|15.361|209.295|15.806|11.078|156|43|3968|1.225|0.890|1.770|0|
|partial|32|native|26.728|10.265|164.529|6.309|170.353|8.478|6.356|808|274.5|3384|1.000|1.000|1.000|0|
|serial|1|adaptive|18.924|6.547|117.831|13.742|130.792|11.978|8.693|92|38|5144|2.094|1.706|2.664|0|
|serial|1|native|15.542|3.800|56.129|6.105|62.270|3.806|3.204|97|49|4352|1.000|1.000|1.000|0|
|serial|32|adaptive|19.441|6.551|118.337|14.769|133.681|13.190|10.172|185|38|5144|1.661|1.338|2.263|0|
|serial|32|native|17.255|5.002|73.467|6.373|79.967|4.817|4.469|593|49|4352|1.000|1.000|1.000|0|

Ratios are median of same-round per-sample ratios rather than quotient of medians. p95 is median of per-sample p95.

## O_DSYNC only (durable pwrite return) + final drain

96/96 unique exact, CSV `tmp/packed-final-dsync-bench-suite-bp1tmh7a/matrix.csv` SHA256 `8d8031a3f8061a5a9d4ebc2bd6d133134bb2496e51e738972ada9dcc285dc8e0`, log `tmp/hardened-dsync-qualified96.log`.

|Workload|Runs|Mode|First ms|Warm ms|Sustained writes ms|Drain ms|Total ms|ACK p95 ms|pwrite p95 ms|Write IO|Flush IO|Guest sectors|Paired total/native|Paired warm/native|Paired pwrite p95/native|Wins vs native (6)|
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|small|1|adaptive|28.374|7.336|151.137|15.324|166.305|12.044|12.044|94|40|1456|1.315|1.108|2.081|0|
|small|1|native|20.847|6.564|119.804|7.300|127.024|5.753|5.752|294|63|1320|1.000|1.000|1.000|0|
|small|32|adaptive|26.868|7.302|156.151|15.313|171.367|11.858|11.858|98|42|1472|1.327|1.171|2.072|0|
|small|32|native|22.722|6.416|122.689|7.434|129.951|5.672|5.671|297|62.5|1344|1.000|1.000|1.000|0|
|wide8|1|adaptive|29.153|8.421|179.195|14.505|194.405|13.618|13.618|101|44|5192|1.448|1.225|2.358|0|
|wide8|1|native|22.117|6.842|124.154|7.501|131.578|5.676|5.676|298.5|64|4400|1.000|1.000|1.000|0|
|wide8|32|adaptive|29.606|8.930|178.485|16.658|193.732|9.531|9.530|191.5|42|5176|1.239|1.048|1.388|0|
|wide8|32|native|24.781|8.645|146.037|7.891|154.109|7.138|7.138|683|63|4432|1.000|1.000|1.000|0|
|partial|1|adaptive|29.284|7.916|168.434|16.039|184.410|12.347|12.346|110|44|3976|1.394|1.225|2.186|0|
|partial|1|native|22.367|6.463|126.023|7.524|133.437|5.818|5.818|300.5|65|3400|1.000|1.000|1.000|0|
|partial|32|adaptive|28.779|8.112|170.609|16.061|186.214|12.256|12.230|154|42|3960|1.323|1.074|1.949|0|
|partial|32|native|23.123|8.010|135.958|7.374|143.777|6.340|6.340|552|63|3384|1.000|1.000|1.000|0|
|serial|1|adaptive|18.726|6.390|109.380|16.895|125.421|9.697|9.697|92|38|5144|2.212|1.761|2.902|0|
|serial|1|native|13.876|3.578|49.704|7.127|56.808|3.172|3.171|65|17|4352|1.000|1.000|1.000|0|
|serial|32|adaptive|19.255|6.390|111.563|17.093|128.902|10.911|10.911|185|38|5144|1.705|1.330|2.317|0|
|serial|32|native|15.371|4.786|68.075|7.947|75.784|4.662|4.662|561|17|4352|1.000|1.000|1.000|0|

Ratios are median of same-round per-sample ratios rather than quotient of medians. p95 is median of per-sample p95.

## Interpretation and release gate

Explicit-fence paired total adaptive/native, 1/32 runs: small 1.181/1.148; wide8 1.312/1.197; partial 1.274/1.225; serial 2.094/1.661. Strong concurrent gain vs older strict singleton (prior separate 240 baseline about 3.6–4.6×); warm concurrent can approach native but not all conditions/latencies. New measured native is somewhat faster than prior baseline; no cross-SHA attribution from wall clock alone.

O_DSYNC-only is stricter fair application-return comparison without inflating native explicit-fence overhead: small 1.315/1.327; wide8 1.448/1.239; partial 1.394/1.323; serial 2.212/1.705. Adaptive RoadNTFS did not beat native sustained in any paired run (0/6 wins versus native for each layout/workload). Native serial 17 flush IO vs strict 38, and current host/guest queue does not provide generic whole128KiB atomic write/FUA semantics that remove required payload→commit persistence order. Peak warm wide32 near parity (1.048), not universal throughput or tail latency parity. Strict driver remains highwater adaptive balanced option; explicit sync fusion and prepared async experiments not selected as default based on current evidence.

Feature/ship scope unchanged: experimental packed-only format, clean native handoff verified through full drain or private validated recovery; bounded fixed-allocation nonresident overwrite, both partial/complete, owner identity and exact physical map, bounded 16 ticket queue and ≤8 group, all state/cache and RMW under serializer, recovery revalidates mapping/CRC and stabilizes selected tail/log before replay/reuse. No production guarantee on arbitrary real NTFS media-corruption, metadata/growth/resident writes, universal native interoperability or Windows automatic replay. Further candidate changes require their own correctness and timing on exact binary separately.
