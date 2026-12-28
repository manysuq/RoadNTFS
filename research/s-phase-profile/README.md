# Locate native S residual latency, then widen DATA completion wave

**Isolated diagnostic/ordinary workload pilot, default wave disabled.**
No real media, host-module loading, or interrupted-write qualification.

The #50 result reduced 38→10 flushes by broadening commitment from 1 to 8
MiB with no robust elapsed-time benefit. The first diagnostic after that
showed 93–124 ms inside S8 DATA transport of 182–219 ms total fsync, with
only ~1 ms spent in the explicit DATA barrier. Its raw file was lost when
the cloud workspace reset; do not use that incomplete series as evidence.
The reproducible matrix below re-measures the same phases with a separate
opt-in candidate in **one identical module**, plus stock native control.

Reused #46's phase attribution and its previously tried one-MiB extent
backend: the latter had not delivered a consistent elapsed gain at that
width. This experiment extends the validated coherent block-buffer/BIO
completion wave to 2048 pages because now the real transaction has that many
pages. Build a full bounded physical-order lock plan (sort O(N log N)),
reject duplicates, create the exact split BIOs, and acquire every clean
target buffer before copying. Submit all waves' complete vectors, drain all
completions, leave existing DATA fence and native decision fence unchanged.
The file owner, physical spans, checksums, SI and native drain are still
validated by exactly the previous path. No new address source, no shortened
map certification and no wire change. Additional bounded heap workspace is
allocated only if wave enabled; the same module's default still uses old
32-page completion batches. No claim that holding the larger set of buffer
refs is optimal for arbitrary files or memory pressure.

## Reproduced matched diagnostic matrix

The same actual registered fragmented 16-MiB target, 8-MiB preallocated
reserve and initial bytes as #50. Same common guest executable, one
16-MiB full overwrite (128 × 128 KiB), one fsync, then complete normal
close/unmount. Four chronologically rotated orders per mode. All 16 runs
(2048 pwrites, 16 fsyncs) validated whole DATA and reserve bytes, native
runlists, both SI fields and $Bitmap. The final image per S mode had an
independent stock ntfs3 read-only boot checking full contents and clocks.

The guest reports elapsed times for user pwrite, fsync, mount/open and drain.
Kernel instrumentation breaks down synchronous elapsed phases inside S:
the DATA transport, checksum and native metadata phases, plus separately
nested block-buffer preparation/copy/submit/wait and whole-file cold
checksum scan. Not CPU-cycle profiling. PID1 process CPU separately uses
CLOCK_PROCESS_CPUTIME_ID, not host counters or all kernel threads. The
counters introduce instrumentation overhead; compare treatment and control
with the same instrumented binary. Do not treat sums of nested scopes or
individually calculated medians as additive.

| Mode | Warm total incl drain, ms | pwrite, ms | fsync, ms | drain, ms | cold total, ms | written KiB / flushes |
|---|---:|---:|---:|---:|---:|---|
| S1 | 377.88 | 110.35 | 204.95 | 56.10 | 711.52 | 16560 / 38 |
| S8 | 405.51 | 145.03 | 209.19 | 57.58 | 745.89 | 16448 / 10 |
| S8wave | 306.77 | 113.95 | 143.96 | 45.25 | 643.02 | 16448 / 10 |
| stock | 169.90 | 117.55 | 33.72 | 19.92 | 213.15 | 16392 / 2 |

| Nested S phase, median ms | S1 | S8 | S8wave |
|---|---:|---:|---:|
| Admission and allocation | 9.50 | 2.02 | 2.70 |
| Both native FILE reconstructions | 5.98 | 1.44 | 1.58 |
| Guard/checkpoint native HOME check | 1.96 | 0.31 | 0.26 |
| Future mapping proof | 7.58 | 1.12 | 1.16 |
| Owner census | 10.32 | 1.41 | 1.25 |
| New DATA checksums | 22.41 | 23.34 | 21.19 |
| First OPEN guard | 4.91 | 4.65 | 4.82 |
| DATA completion transport | 71.65 | 117.40 | 58.43 |
| DATA fence | 4.52 | 0.64 | 0.76 |
| Native decision incl checksum and fence | 34.12 | 24.90 | 23.62 |
| In-memory publish | 2.02 | 0.49 | 0.46 |

For S8, the transport's 117.40 ms includes approximately 40.75 ms
buffer preparation, 14.16 ms copying and 56.02 ms submit/wait; the
candidate's 58.43 ms transport comprises approximately 40.80 ms prepare,
7.30 ms copy and 9.96 ms submit/completion. Queue and host segmentation can
turn its 17 submitted BIOs into different hardware request counts. The
same 4096 DATA pages are submitted in two waves instead of 128 small
batches. Actual guest bytes and flushes **do not change**. The kernel
whole-file cold verification remains ~268–277 ms in the two wide modes;
it is not optimized here.

All four paired diagnostic warm totals favored the wave: **0.540,
0.817, 0.773, 0.687×** elapsed vs old S8. The first comparison's
old S8 pwrite was an outlier (276.6 ms rather than 107–158 ms);
old S1 likewise had a 539-ms pwrite outlier. Do not attribute all of that
gap to DATA scheduling. Compare the fsync phase, which is much more stable:
151.27/231.87, 139.26/202.16, 148.66/216.22 and 130.13/190.53 ms
(candidate/base) in the four rounds. Independent medians show 405.51→306.77
ms warm, 209.19→143.96 ms fsync, and roughly 117.4→58.4 ms attributable
to the DATA completion path. Stock warm 169.90 ms: the candidate still
takes about 1.8× that by ratio of medians. Wave/stock paired warm ratios
are 1.723, 1.432, 2.006, 1.775. Its cold median 643.02 ms vs stock
213.15 reflects the strict cold checksum/admission scan and normal open,
not an unexplained storage-write-only gap.

This is strong *diagnostic QEMU evidence for this workload*, not a physical
storage throughput or crash-recovery claim. Leave opt-in. The next question
would be reproducibility without instrumented timing and full ordinary
mixed layouts at the same width, not removing the required barriers.

[Raw matched profile](matched-profile.json).
