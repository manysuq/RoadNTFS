# Actual kernel M4 matched matrix, 3f8eaed

48/48 samples pass, same prepared 1/32-run seeds, same actual 128KiB
O_DSYNC pwrite+fsync+syncfs, FIRST/WARM, 16 repeated writes + final
drain. Six rounds each. M3 async baseline vs coalesce alone vs combined
coalesce + already-durable commit fence vs actual native ntfs3.
Independent raw/nonjournal, target data, map/bitmap and native clean checks
on every run; no native dirty journal claim. Native metadata semantics
different and strict redo retains full-data old/new crash recovery.

| Runs | Mode | First ms | Warm total ms | Warm pwrite ms | SUSTAIN + drain ms | SUSTAIN sectors | SUSTAIN flush | skipped |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
|1|native|12.256|3.715|3.317|55.343|4352|49|0|
|1|async|14.073|6.212|5.730|148.364|9000|75|0|
|1|coalesce|13.537|6.235|5.755|145.404|5672|75|13|
|1|both|13.255|6.009|5.738|143.929|5672|42|13|
|32|native|14.017|4.548|4.181|73.622|4352|49|0|
|32|async|13.734|6.284|5.816|159.628|9000|75|0|
|32|coalesce|13.676|6.211|5.769|148.733|5672|75|13|
|32|both|13.441|6.001|5.727|146.888|5672|42|13|

Real checkpoint coalescing reduces repeated workload home sectors
37%; already-durable ACK fence reduces measured total flush 44%.
Elapsed benefit much smaller, no native parity. Warm pwrite unchanged
because two strict payload/marker boundaries remain. Difference
native 1/32 warm total 1.62x/1.32x and sustained 2.60x/2.00x.
Repeated workload only, not disjoint/random claim. Actual total stats
may include pending previous FIRST/WARM home work in sustained drain.

CSV SHA a3b7164fe5eb842ce949781d60ad5aa68e927d466b4c2261bf43ae02df96095a.
Verified module tmp/binaries/redo-m4-verified.ko SHA
44aa8bcd60a085a0ddb28b07379a352d2eb0fa43345af339b6fc7b8918a52579.
