# Actual buffered vs native: qualified first hot workload matrix

Final independent normal module `fa9bac9284f4490400ec1aa1907931e7e437c75368bb1c090aa358ccb73a10c5`,
source `21c8a43ad56ff64ec95cf50c5f2cf14aa112f4bb`, full actual correctness
`BUFFERED_PAGECACHE.md`. Guest SHA `43967791cb2a718c37e33eb06982869eb7b357db72e307e0316e113d8fe113a0`,
harness SHA `89ef1b25161c53813c3c9d47f082ef266ae9f411f8e3352f8438d2fb558a12d0`.
Same verified no-delay module throughout; same native kernel/guest QEMU,
CPU8-9, pinned private seeds, deterministic high entropy bytes generated
before measured phases. No competing NTFS peer VM/build/writes. All144/144
unique exact native + raw/owner/bitmap/final drain verified, no excluded row.
`tmp/packed-buffered-bench-suite-1iy7s58i/matrix.csv` SHA256
`b5a3cf872491b5488ccf588fe4e6d7c8bcaf3a706019aef2f1f9ca298eec249c`;
`tmp/buffered-native-qualified144.log`.

Six randomized rounds × two target run layouts (1/32) × six workloads ×
two modes. Both native and RoadNTFS use actual O_RDWR without O_DSYNC,
verified via F_GETFL. `FIRST/WARM` one launch each after prior warm read;
not cold-cache claim. Long 128 calls/stream with persistent threads within
phase, no per-call fsync, then actual fsync once per file and complete close/
unmount drain, timed separately. Small=8×4KiB lanes, wide=8×16KiB lanes,
partial=8×(4KiB+17) at B−7, serial=1×128KiB, walk=1×4KiB walks 32 pages,
multi=8×4KiB across two existing 128KiB files. Repeated hot fixed allocation
logical accepted bytes, not unique sequential bytes or physical media MB/s.
Native ordinary ACK and new buffered ordinary ACK are the matched semantics;
strict mode (separate baseline) was never relabelled. Native need not
provide the same in-flight full-postimage old-or-new guarantee; our actual
writeback retains that stronger proof and native-clean final drain.

Median milliseconds, paired ratios are medians of six *round-wise* ratios,
not ratios of separately computed medians. `write ratio` measures ordinary
acceptance only, `total ratio` includes final actual fsync + clean drain.

| Work | Runs | Buffered long write | Native long write | Buffered fsync | Native fsync | B drain | N drain | B total | N total | write ratio | total ratio | write wins/6 |
|--|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
|small|1|7.375|8.646|11.744|9.676|15.907|6.898|35.242|25.690|.808|1.324|5|
|small|32|13.443|8.208|11.742|9.890|16.082|7.037|41.149|25.609|1.601|1.607|0|
|wide8|1|16.531|19.720|12.560|9.553|16.170|7.037|46.417|36.243|.824|1.247|6|
|wide8|32|25.080|22.542|12.648|11.206|18.543|7.006|56.415|41.006|1.132|1.401|1|
|partial|1|9.979|12.000|12.464|9.854|17.203|7.266|40.677|28.875|.806|1.407|5|
|partial|32|15.889|13.767|12.845|10.761|18.372|7.155|47.614|31.924|1.151|1.528|0|
|serial|1|6.787|8.295|12.030|9.515|16.331|6.897|34.961|24.544|.842|1.438|5|
|serial|32|7.888|10.449|11.747|10.962|18.308|7.274|38.009|28.815|.755|1.327|6|
|walk|1|1.014|1.279|11.765|9.091|16.112|7.035|29.130|17.706|.826|1.645|5|
|walk|32|1.522|1.139|11.910|10.821|18.062|7.325|31.541|19.323|1.296|1.641|0|
|multi|1|6.034|7.695|16.603|12.177|15.920|7.133|39.048|26.754|.821|1.449|5|
|multi|32|9.031|7.372|16.990|12.681|16.452|7.700|42.533|27.884|1.298|1.573|2|

**Actual ordinary acceptance:** wins 40/72 matched pairs, medians 15–25%
faster in most contiguous cases and serial fragmented, slower in highly
fragmented small/concurrent cases. Actual p95 serial buffered .081/.091ms
vs native .114/.121ms (1/32 layouts); fragmented small .023 vs .013ms.
Not unconditional latency superiority. **Actual final fsync + drain:**
all but one paired sample slower native; total ratios1.247–1.645. Actual
FF counts 4 vs native2, multi6 vs3. All buffered hot samples commit one WB
epoch (small 8 pages/8 runs, partial24/8, wide/serial/walk32/1), multi two
epochs, 8 total pages/8 runs. 1040 or130 actual accepted calls coalesced
according to normal VM semantics, no artificial delay or benchmark-only
behavior. `BUFFERED_BASELINE.md` original strict ordinary API was 1040 or130
epochs on same workload and orders-of-magnitude slower; this transition
changes ordinary ACK semantics explicitly, does NOT improve strict ACK by
those factors. Still stronger durable writeback units, existing strict
option preserved. Current proof is only fixed allocated overwrites, not
new file/growth or sustained unique-byte streaming. Next fair test should
write distinct sequential blocks and measure full fence, then consider
larger bounded WB epochs, not merely optimize hot-coalescing benchmark.
