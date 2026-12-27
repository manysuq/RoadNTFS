# Existing generic buffered packed DATA WAL versus stock ntfs3

No new kernel code. The comparison builds the project's current root
module unchanged. Both drivers run the same application on copies of one
normally initialized synthetic NTFS image; the separate 16,859,136 B arena
is allocated in both copies. No typed S/F selector is active. Each starts
with the same 16 MiB target and reserve; does 64 sequential four-page
overwrites, one fsync per 16 KiB, a total of 1 MiB; includes native HOME at
final clean unmount. Full target bytes, reserve and allocation bitmap
checked externally after each measured run.

| 7.3.8 2-vCPU QEMU TCG, 3 paired runs | Generic packed DATA | Stock ntfs3 |
|---|---:|---:|
| Total sectors written, incl unmount | 5632 (2816 KiB) | 3072 (1536 KiB) |
| Flushes | 256 | 65 |
| Sector reads during timed work | 2048 (1024 KiB) | 0 |
| Marginal median complete elapsed | 954.77 ms | 395.10 ms |

Paired generic/native elapsed ratios **4.57, 0.92, 2.42** (median **2.42×
longer**). Timings are too dispersed to infer universal throughput or
physical-device parity. Disk I/O counts repeated exactly across these
trials. This is a more useful, already-implemented F fallback comparator
than comparing different request sizes or declaring the synthetic guarded
F prototype the project's only DATA writer. An independent S authority
may not overwrite this arena or change its native owner map while generic
DATA is pending. A real joint checkpoint/ownership handoff is still required.

## Existing full-page fast path on the same small-fsync workload

Run `paired.py --fullpage` for three rotated triples of the *same* root module
with and without its existing full-page overwrite flag, plus stock ntfs3.
No feature code changed. Every trial completed all 64 application writes,
64 fsyncs and clean unmount. Full files and bitmap were independently read;
all 576 per-request timings are retained in fullpage-64x16k.json.

| 64 × 16 KiB | Generic | +full_page | ntfs3 |
|---|---:|---:|---:|
| Complete work median (ms) | 681.1 | 661.6 | 385.2 |
| Per-guest p95 median (ms) | 12.86 | 13.27 | 8.30 |
| Reads in measured interval (KiB) | 1024 | 0 | 0 |
| Writes through unmount (KiB) | 2816 | 2816 | 1536 |
| Flushes through unmount | 256 | 256 | 65 |

Full-page/native complete within-round ratios 1.640, 1.717, 1.547; median
**1.640× longer**. Full-page/regular ratios 0.751, 0.971, 1.029; median
0.971, so skipping old-page fetches does not explain most of the gap on
this workload. Regular/native was 1.768× in *this* series. Do not compare
it as a code change against a different, noisier previous series. These
are emulated 2-vCPU guest measurements, not guaranteed device throughput.
