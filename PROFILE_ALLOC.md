# Dedicated guest-only allocation profile (not production)

Independent branch from the verified `3aa7949` batch stage; deliberately
instrumented for isolated disposable QEMU guest testing. No filesystem
algorithm change. Linux 7.3.8 tracefs did not expose Rust functions for the
function profiler and kprobe explicitly rejected `rntfs_bulk_prepare` as
notrace, so instrumentation uses `ktime_get_ns` inclusive phase counters
owned by the single active allocation transaction thread. Other tasks do
not contribute. Rust guard records ownership audit, transaction and CRC;
C wrapper records precise prepare/commit/refresh, read/write/flush and whole
bounded bulk path. Durations captured before printing. Guest console
loglevel suppresses KERN_INFO: the dedicated guest reads only marker lines
from its own `/dev/kmsg` after timing. Not host ftrace, no real devices or
host module loading. Instrumented timing is NOT a comparative benchmark.

Three fresh byte-identical private synthetic image pwrite trials, same
45389-byte fully initialized payload and O_DSYNC+fsync+syncfs. Independent
native and raw validation on all three. Median inclusive values:

| Phase | Calls | Median ms |
|---|---:|---:|
| whole bulk locked | 1 | 49.699 |
| prepare | 1 | 12.950 |
| commit | 1 | 35.015 |
| refresh | 1 | 0.482 |
| ownership proof | 2 | 4.836 |
| journal transaction | 1 | 33.115 |
| durable internal flush | 9 | 22.259 |
| raw writes | 6 | 1.327 |
| contiguous run writes | 2 | 4.785 |
| target-group writes | 3 | 1.010 |
| logical disk reads | 2641 | 4.252 |
| CRC32C | 36 | 0.943 |

Intervals are inclusive and overlap; don't sum columns. There are 9 flushes
inside allocation transaction and 10 observed by timed guest workload after
explicit fsync/syncfs. The dominant internal flush latency cannot be
removed without altering durability. CRC is a small portion. A promising
safe CPU optimization is grouping the repeated 1 KiB MFT-record reads
inside a proven physical 4 KiB cluster while retaining every validation and
old-overlay check. This does not change write ordering or initialization.
Reproduce `RNTFS_CPUSET=8-9 python3 scripts/profile-alloc.py` with locally
valid affinity on this dedicated branch. Source is instrumentation only,
not recommended for actual device use. Exact output in
`results/alloc-instrumented-profile.txt`. Earlier first instrumented guest
succeeded in pwrite but console had no marker lines; excluded from timing.
