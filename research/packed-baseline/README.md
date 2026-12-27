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
