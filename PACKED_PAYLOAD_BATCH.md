# Experimental packed pool completion batching

Isolated kernel clone, baseline `69657c5` plus `7c725dd` (exact `vfs.c`
explicit initialization hardening from peer `d8080ef`, no other driver source
changes). The existing packed private 274×4096-byte log format is unchanged.
This is not native NTFS `$LogFile`, not production readiness, and not a
metadata/allocation extension. Fixed-map DATA-only strict writes, same old/new
and recovery checks, native inspection after private recovery/clean drain.

New mount option: `experimental_redo_packed_payload_batch` requires packed
async mode and the existing payload batch policy. It affects only a validated
protected draft with >32 pool blocks (max 258). The cache is initialized and
mounted-anchor identity, trusted range, modulo layout, header shape and count
are checked. The **old-free frontier** is proved in Rust under the writer lock;
C is a second narrow range/geometry check, not an independent state parser.
One bounded 258-entry BH reference array is allocated only for the flag.
Acquire all references and sorted locks before mutation, verify clean buffers,
submit all one/two physical-span payload blocks under a plug, wait all and
return EIO on any completion failure. No certificate, tail, or HOME block is
part of this callback, no fallback after an attempted write. An ordinary
payload barrier then separate certificate and second barrier remain mandatory;
when sharing synchronous fusion, the existing shared two-barrier rules remain.
The flag-off path, format, exact ownership/range reconstruction, warm frontier
stabilization, partial RMW, queue/fence decisions, all capacity and cleanup
rules are retained. The generic old batch cap32 is not expanded.

## Verification

Arch guest 7.3.8, only disposable private regular-file QEMU clones, no host
loads, mounts or real device access. Full Rust parser/core suite **163 passed,
2 historical ignored**, including **432** forward/reverse/eager/torn wrapped
pool cuts, all-completed-after-error and max258 model. Kbuild/MODPOST/BTF clean.

Preserved normal SHA256:
`3e4e1387bd792775028a5abd1bcfa8ab81f8cb5c423fff5016051738a237e8d6`
(`tmp/binaries/packed-pool-batch-normal.ko`), rebuilt byte-identically.
Test-only delayed SHA `792927452eec0d6652536386537ceddbb85712ed7100de00e13de8fc63fa4086`
(`tmp/binaries/packed-pool-batch-delay-test-only.ko`); separate max joint
no-fit test-only SHA `d033e03f12bf9a3054074a7273e893a8913eb1d92ddd32dc9edaec7bcda1b8dc`
(`tmp/binaries/packed-pool-joint-delay-test-only.ko`). Never time delayed modules.

- `tmp/redo-packed-pool-normal-suite-8ffxg7s9`: 18 serial 128KiB writes,
  18 actual pool callbacks/594 blocks/2 wraps/0 failed, exact complete raw/home
  and independent native read. Same-SB/remount and explicit-format guards.
- `tmp/redo-packed-pool-delayed-suite-n2e8mit5`: true 8×16KiB group (33 pool
  blocks, 264 sectors), true 8×128KiB group (258 pool blocks, 2064 sectors in
  two requests issued before the first completion), two successful flushes,
  durable ACK and old raw HOME at cut, exact CRC/owner/physical postimages and
  independent native reads after recovery. Max selected payload WRITE EIO
  (merged 2032-sector request) while the other completes, no flush/certificate,
  all original callers EIO, native OLD. Wrap27+6 spans after retired cursor231:
  both issued before first completion, old raw HOME plus exact pending cert;
  the earlier pinned hardened module `231d05ce…` recovers the same format.
  Wrapped second-span WRITE EIO (48 sectors) gives no marker/ACK and prior
  HOME exactly; failed second FF gives a whole unacknowledged cert and exactly
  NEW after recovery. No claim that every possible physical device behaves
  identically; modeled cuts and actual selected I/O faults only.
- `tmp/redo-packed-pool-joint-max-suite-w950qe1c`: actual prior full258 draft
  then 8×(128KiB−17) partial group rounded to 256 data postimages. Full old
  capacity cannot fuse; old HOME and tail durable before reuse. Trace four FF
  with positive completion sectors [2048,8,2064,8], both new pool requests
  issued before first completion, exact preserved first7/last10 bytes per
  lane and full raw/non-target equality. Native exactly NEW after recovery.
- Restored byte-identical normal module flag-off regression suites: partial
  (`gpldpx0l`), adaptive (`cxh93pzq`), synchronous fusion (`oceh1sef`) all PASS.
- Separate peer literal raw/CRC/trace/native verifier PASS, reviewer commit
  `5c6c815`, separately checked joint max no-fit after that commit.
- Diagnostic six-row high-entropy O_DSYNC-only smoke
  `tmp/packed-final-dsync-bench-suite-8hexm879/matrix.csv` PASS with actual
  17 wide8 group callbacks and 18 serial callbacks. Smoke is not qualified
  latency evidence.

The actual improvement under investigation is removing sequential completion
waits between the 32-block chunks of the same protected payload phase, not
reducing durable barriers, and not changing the caller's ACK/drain semantics.
Subsequent qualified benchmark must retain every matched sample and exact
byte/bitmap/counter check. Serial two-barrier latency floor remains.

## Qualified matched benchmark

`tmp/packed-final-dsync-bench-suite-w9m_eoj3/matrix.csv`, SHA256
`20de670b961eded7cdb062597db385251d2d5a96728fa255ec5886c4d4fab3a0`.
72/72 exact, six independently randomized repetitions per layout/work/mode,
unchanged normal module above; identical high-entropy bytes, O_DSYNC-only
actual pwrite return, final close/unmount/drain included; no extra per-call
fsync/syncfs. Reported latencies are virtual guest/device on this host, not
physical transfer rate. FIRST is the first exercised warmed-open write,
not a cold cache. Native stock also checks mapping/bitmap and exact raw DATA;
private mode does not imply full native metadata/update feature parity.

| Workload/runs | Adaptive sustained ms | Batch sustained ms | ntfs3 sustained ms | Median matched batch/adaptive | Median matched batch/native |
|---|---:|---:|---:|---:|---:|
| wide8/1 | 207.277 | 187.257 | 140.972 | 0.944 | 1.388 |
| wide8/32 | 194.397 | 196.571 | 157.682 | 1.002 | 1.243 |
| serial128K/1 | 124.477 | 123.855 | 59.352 | 0.993 | 2.116 |
| serial128K/32 | 130.346 | 127.810 | 77.619 | 0.983 | 1.647 |

Batch/adaptive was faster in 5/6, 3/6, 3/6, 6/6 sustained pairs respectively.
Warm serial medians 6.301→6.109 ms (native3.724), 6.323→6.238 ms
(native4.602), paired ratios .974/.991. Median wide8 actual pool calls14.5/14
(all triggered groups 33 blocks); serial exactly18 calls594 blocks2 wraps.
Serial actual sustained completed flush counts both38 vs native17; sectors
both5144 vs native4352. No robust substantial elapsed gain despite actual
full completion concurrency; keep opt-in, not baseline. Every measured
row preserved, no cross-session ratio used as matched evidence.
