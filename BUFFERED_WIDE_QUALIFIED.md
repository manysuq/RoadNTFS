# Wide ordinary buffered streaming: qualified 60/60

Normal module `67d8099891f06b53e28b129f8f3f3cae1a1149d5a8705f9cf02dcba49cf1b84a`,
source `8421b1cbcd7ac057985ed6c50b41c66f336d0f55` + harness-only regression
log fix `853d0c4f093f0756ec4de0dc4365e41cf8c66a6d`. Existing 32-page normal
regression `tmp/redo-packed-buffered-normal-suite-mmjgua3d` and delayed full
regression `tmp/redo-packed-buffered-delayed-suite-886r24hu` both PASS;
normal restored byte-identically after each test-only build. No warning in
normal/delayed Kbuild. Independent wide actual raw/trace verifier `06bc01f` in
`roadntfs-redo-review`. See BUFFERED_WIDE.md for proof and scope.

## Matched measurement

CSV `tmp/packed-buffered-stream-bench-suite-r6swxky9/matrix.csv`, SHA256
`5acc66e069937e81137344a576e45e3cc14de93a2f762ce4bd4287cf3fcf20c9`,
`tmp/wide-stream-qualified60.log` exit0. Smoke10 separately retained, not used
in qualified results. 60 rows = six randomized rounds x 2 workloads x 5 modes,
identical seed and normal SHA, same ordinary O_RDWR (no sync/direct/append),
16 MiB distinct high entropy DATA, 128 x 128 KiB accepted pwrite calls, one or
four persistent lanes. FIRST/WARM lane heads only; long stream touches all
remaining cold pages. Actual final fsync and clean unmount separately timed,
complete post-drain native and raw/ownership/map verification all rows. Same
private 64 MiB seed SHA `833df24acffe7c7b28e6571eb35de8373b4b2a401675e1370a7cdbbba9edfa64`.
Same QEMU 2 vCPU/CPU8-9, no concurrent nonmatrix work. Host Btrfs, virtual
storage timings not physical-device throughput. Native may update metadata,
our fixed DATA-only mode has deliberately narrower functionality and durable
postimage certificate semantics.

Medians of times (ms), NOT ratios of independent medians; last three columns
are separately computed medians of **within-round** ratio to native. All rows
and timing outliers retained. Independent columns need not sum to median total.

| work | mode | first | warm | acceptance | fsync | close/drain | total | acceptance/native | fsync/native | total/native |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| serial | buffered32 |13.247|.538|512.163|904.504|37.076|1456.791|18.054|34.337|21.749|
| serial | fast32 |7.751|.545|23.406|935.272|37.939|1004.336|.852|34.655|15.125|
| serial | wide128 |7.856|.504|27.135|481.495|31.580|542.697|.948|18.121|8.066|
| serial | max256 |7.868|.541|25.373|414.371|31.413|469.249|.875|15.463|6.941|
| serial | native |5.955|.565|27.945|26.621|11.864|67.121|1|1|1|
| four lanes | buffered32 |28.280|.732|516.750|903.157|37.791|1453.549|12.877|36.465|19.257|
| four lanes | fast32 |10.479|.973|37.268|922.121|39.164|999.302|.869|37.511|13.058|
| four lanes | wide128 |10.914|1.235|35.586|497.325|33.196|567.076|.886|19.806|7.112|
| four lanes | max256 |11.598|.914|37.280|415.240|32.747|497.384|.973|16.821|6.192|
| four lanes | native |9.460|1.070|41.264|25.107|12.093|78.151|1|1|1|

Fast32 accept faster 5/6 in both workloads, wide128 4/6 serial and 5/6 four
lanes, max256 4/6 serial and 3/6 four lanes. No buffered mode full durable
completion faster than native in any of 48 matched comparisons. Max256 vs
buffered32 paired total ratios .324/.337 (~3.09x/2.97x faster), acceptance
.051/.071, fsync .453/.455. Acceptance now near native and sometimes faster;
**full durable end-to-end remains ~6–7x native**. Severe actual timing
outliers retained (max total ms buffered32 3033.77/4048.965, fast32
3550.273/3560.588, wide128 564.831/2999.710; max256 510.364/512.931).

Actual median sustained reads (serial/four lanes) buffered32 4064/3968,
all three optimized paths **zero**, native zero. Normal fast/wide/max each
4096 actual cold full pages, zero fill reads/short fixes for this workload.
WB epochs 128,128,32,16; sustained write sectors 67760,67760,66176,66048;
flush completions 300,300,96,64. Native write sectors32784 and 2 flushes.
Same logical workload, sector counts are virtual guest block I/O not SSD
physical NAND. The remaining major barrier is repeated certification and
payload/HOME submission inside fsync: max256 still 16 durable epochs and
final clean HOME transfer. Separate proposed 16 MiB single-active streaming
arena, independent descriptor/selector and guarded reuse, is a research
format only until separately proven. Never weaken or replace the proven
1 MiB mode to claim parity.
