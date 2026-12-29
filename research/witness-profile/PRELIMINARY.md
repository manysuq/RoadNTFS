# Partial clean profile after #66 — preliminary, not parity

The isolated cloud QEMU toolchain/workspace was reset after these measurements.
These are the preliminary observations from one matched high-entropy revisit
trial on each fixture: 64 serial buffered 16-KiB overwrites, one fsync per call,
warm elapsed through close/unmount. Four sparse arms completed; only the dense
one-fence Witness row was collected before the reset. **No optimized benchmark
is claimed.** Each captured row was emitted only after the clean full-image
oracle (Road), independent native streams/bitmap checks and read-only ntfs3
boot (all arms); Witness also passed a clean Witness reopen. Instrumentation
aggregated monotonic elapsed counters in the isolated lab kernel module and
measured guest PID 1 CLOCK_PROCESS_CPUTIME_ID around mount and warm intervals,
including its own syscalls. This is not whole-guest/host CPU. Existing actual
diskstats were preserved; time fields are guest cumulative service times, not
disjoint wall time. No production changes, interruption, real device or atomic
capability change. Full raw profile and reproducibility source were lost on
reset; treat these as preliminary observations, not the final reproducible set.

| Fixture | Arm | Warm elapsed ms | App CPU ms |
| --- | --- | ---: | ---: |
| sparse | #63 two-phase adaptive S | 300.6 | 167.4 |
| sparse | #66 one-fence Witness | 276.8 | 163.8 |
| sparse | #66 Witness split control | 336.3 | 181.8 |
| sparse | distro ntfs3 | 172.5 | 47.3 |
| dense | #66 one-fence Witness | 349.1 | 217.9 |

Inclusive elapsed components (ms, totals over 64 writes including final close
where applicable). Nested rows are **not additive**: admission contains
checkpoint-group reconstruction, exact home comparison, parser, complete
proof and census; decision contains its final fence, fence is an inclusive
sum across all uses; drain includes HOME and cursor work. Source/alloc include
existing scratch and source construction, not only raw allocator costs.

| Section | Sparse #63 | Sparse Witness | Sparse split | Dense Witness |
| --- | ---: | ---: | ---: | ---: |
| Publication | 253.6 | 230.4 | 283.6 | 302.0 |
| Allocation/scratch | 29.5 | 29.7 | 29.2 | 27.7 |
| Adaptive window planner | 17.4 | 16.5 | 17.9 | 17.3 |
| Rebuild expected native FILE | 25.1 | 24.6 | 23.2 | 23.9 |
| Native admission | 22.1 | 22.3 | 21.5 | 74.8 |
| - Checkpoint-group reconstruction | 7.7 | 9.0 | 7.3 | 7.7 |
| - Exact HOME comparison | 2.1 | 2.0 | 2.4 | 2.2 |
| - Future parser | 0.9 | 0.9 | 1.2 | 0.8 |
| - Exact future affine proof | 1.7 | 1.4 | 1.4 | 1.5 |
| - Full live census | 9.5 | 8.8 | 9.1 | 62.4 |
| Source/CRC | 4.3 | 4.0 | 8.4 | 3.9 |
| OPEN/guard | 38.8 | 35.6 | 32.6 | 37.4 |
| Read old destinations | — | 18.1 | 27.6 | 20.5 |
| Vote choice | — | 0.1 | 0.1 | 0.2 |
| Old destination group (inclusive) | — | 18.6 | 28.1 | 21.0 |
| DATA completion | 26.4 | 21.5 | 26.4 | 30.5 |
| Decision including fence | 55.1 | 48.4 | 61.3 | 56.2 |
| All fences (inclusive) | 75.5 | 49.6 | 76.4 | 54.2 |
| Checkpoint/drain | 4.7 | 4.3 | 4.4 | 4.3 |
| Close certificate | 1.7 | 1.7 | 1.8 | 1.9 |

Observed guest diskstats timings, sparse, ms:

| Arm | Mount read | Mount write | Mount flush | Warm read | Warm write | Warm flush |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| #63 | 142 | 2 | 1 | 0 | 126 | 69 |
| Witness | 183 | 1 | 1 | 12 | 94 | 47 |

Sparse strict census verified 64 snapshot cache hits, 1,088 live block reads
through the coherent cache (not 1,088 device reads), 5,571,200 bytes compared.
The mandatory exact census grows with live MFT size, unlike the small data
write. Sparse witness arithmetic itself consumed roughly 0.1 ms, far less
than reading old destinations. Sparse CPU gap to stock is ~116.5 ms even as
drive flush count approaches stock. Work not accounted by actual flushes
includes repeated native reconstruction, full live bystander census,
allocation/zeroing and serial I/O groups. The one-fence improvement is
real in the count but not a sufficient explanation of elapsed time.

## Next bounded experiment

1. Reuse two mount-private, zeroed typed-work scratch allocations instead
   of reallocation on every S generation; preserve fresh initialized
   storage, lifetime until supersession/close, and existing error latch.
2. Memoize only *deterministically constructed* native old/checkpoint
   GROUP bytes of the admitted predecessor, binding exact epoch/layout,
   mount parser/immutable origin and full mask/cursor identity. A mismatch
   rebuilds normally; never reuse an old live disk comparison, skip a
   bystander, relax the actual DATA/mask proof, or skip a live census.
   A dual-positive clean control must regenerate and compare every byte.
3. Group four independent old-destination reads and two independent D
   replica submissions under coherent cache references; still wait for
   every completion, issue the same final fence and preserve existing
   H/C barriers, no REQ_ATOMIC or fictitious queue feature. Explicitly
   retain the gap between guest BIO size and device atomic guarantee.
4. Isolate ablations, paired #63/#66/ntfs3 controls, full byte oracle and
   native readbacks. No 'atomic' qualification when virtio reports 0/0.

These are prospective design steps, not implemented or measured yet.
