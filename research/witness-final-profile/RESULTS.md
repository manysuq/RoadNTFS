# Final registered Witness hot-path profile and stopping point

**No performance optimization claimed or enabled.** This is an observational
module layered on #69, same ordinary path, complete current validation and
unchanged wire/durability ordering. Comparison is native ntfs3 on the same
synthetic QEMU configuration: 64 serial 16-KiB high-entropy overwrites with
one fsync each, sparse and dense native MFT seeds. Three matched trials
per fixture/mode, then one bounded separate diagnostic split of OPEN.

The control has the new observational counters disabled and the profiled arm
enables them in the **same module**. The first 18-run module SHA256 is
`062db6ea7366a8e333a0939b6d388daf14fc9d4c9711afd06153c73a83e7172a`; the subsequent 6-run
OPEN-split module is `87e0e6474564b2b5a09a5a48fca82ec0392016249e2e4b4e1ae91a2225e6e2f5`.
Stock 7.3.8 ntfs3 SHA256 `a60e0cbc2451d776dd68ba785f37690edac80d84c9212c2a268547e8ff371c40`.
Exact underlying source revisions 8d1471a and 1e9f194 are retained.

## Matched wall and CPU

Milliseconds (medians of three trials); warm includes close/unmount.
Guest app CPU includes its own syscalls, not aggregate VM/host CPU.
After-first is the median of each trial's 63 later fsync calls, then
the median across trials; the first fsync is included in warm wall.

| Fixture | Writer | Mount/open | Warm wall | Warm CPU | pwrite Σ | fsync Σ | First fsync | After first p50 | Drain | Write KiB | Cold flush |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| sparse | #69 control | 263.16 | 249.02 | 136.92 | 10.97 | 209.93 | 51.59 | 2.42 | 26.51 | 1600 | 73 |
| sparse | #69 profile on | 297.64 | 228.15 | 131.52 | 10.63 | 191.30 | 50.88 | 2.20 | 26.19 | 1600 | 73 |
| sparse | stock ntfs3 | 43.52 | 139.40 | 40.58 | 10.54 | 120.28 | 44.62 | 1.06 | 8.88 | 1536 | 65 |
| dense | #69 control | 335.52 | 293.95 | 192.16 | 11.36 | 253.03 | 53.83 | 3.14 | 27.44 | 1600 | 73 |
| dense | #69 profile on | 381.63 | 322.84 | 205.69 | 10.89 | 276.13 | 55.27 | 3.16 | 26.90 | 1600 | 73 |
| dense | stock ntfs3 | 48.63 | 143.41 | 41.19 | 11.01 | 122.47 | 50.01 | 1.07 | 8.24 | 1536 | 65 |

The unprofiled #69 control takes **1.79x sparse / 2.05x dense** stock warm time in this matrix.
After its first fsync, the median individual call takes
2.27x /
2.92x stock time.
This workload is serial, so it cannot hide one call's persistence latency
behind the next call without changing ACK semantics.

| Fixture/trial | Control warm | Profile warm | Stock warm | Profile vs control |
|---|---:|---:|---:|---:|
| sparse 1 | 231.05 | 228.15 | 128.86 | -1.3% |
| sparse 2 | 263.51 | 225.69 | 142.05 | -14.4% |
| sparse 3 | 249.02 | 246.93 | 139.40 | -0.8% |
| dense 1 | 293.95 | 332.62 | 157.56 | 13.2% |
| dense 2 | 339.49 | 298.00 | 136.62 | -12.2% |
| dense 3 | 266.59 | 322.84 | 143.41 | 21.1% |

The enabled-vs-disabled values are mixed and sometimes differ ~12–21%;
we do not call the timer-induced wall variation an improvement or
regression. Use the profiles to locate orders of magnitude, the
disabled-to-stock pairs for elapsed comparison. Prior #69 data remain
independent.

## Where the time is spent

| Section (inclusive elapsed) | Sparse ms | Dense ms |
|---|---:|---:|
| Publication | 182.76 | 266.40 |
| &nbsp; Allocation / fresh zeroed scratch | 20.35 | 19.74 |
| &nbsp; Relative/native window planning | 18.72 | 20.17 |
| &nbsp; Expected old/future FILE and guard construction | 14.26 | 13.95 |
| &nbsp; Native future admission | 14.12 | 66.32 |
| &nbsp;&nbsp; Checkpoint reconstruction | 0.57 | 0.66 |
| &nbsp;&nbsp; Exact HOME comparisons (also drain) | 1.82 | 1.85 |
| &nbsp;&nbsp; Future parser | 0.98 | 0.93 |
| &nbsp;&nbsp; Full affine physical mapping proof | 1.42 | 1.47 |
| &nbsp;&nbsp; Complete live census | 8.86 | 60.40 |
| &nbsp; Source/CRC | 4.21 | 4.04 |
| &nbsp; OPEN / active guard (see split below) | 37.79 | 38.50 |
| &nbsp; Old DATA read wave | 8.15 | 10.99 |
| &nbsp; Vote choice | 0.09 | 0.07 |
| &nbsp; DATA transport | 22.51 | 27.61 |
| &nbsp;&nbsp; DATA plug+completion wait | 19.67 | 25.10 |
| &nbsp; D including fence | 37.27 | 48.85 |
| &nbsp;&nbsp; D replica transport without fence | 16.63 | 22.78 |
| &nbsp;&nbsp; D plug+completion wait | 15.36 | 21.16 |
| All fences, across stages | 53.62 | 59.41 |
| Checkpoint/drain worker | 4.67 | 4.61 |
| Final close certificate | 1.94 | 2.43 |
| Writepages, inclusive | 189.93 | 274.16 |
| Buffered commit, inclusive | 187.07 | 271.11 |
| Typed pwrite, inclusive | 9.88 | 10.16 |
| Kernel fsync, inclusive | 190.69 | 275.50 |

Subrows are nested, not additive. HOME includes a few additional native
checkpoint checks. All-fences spans D and other session barriers; never
add it to D including fence. DATA/D wait rows include submission,
plug finishing, and waiting for every completion. Kernel fsync and
writepages include commit/publication. Distro stock has no internal
Road instrumentation; guest pwrite/fsync, CPU and actual diskstats
provide the matched comparison.

| Fixture | Writer | Mount read service | Warm read service | Warm write service | Warm flush service |
|---|---|---:|---:|---:|---:|
| sparse | #69 control | 149 | 20 | 99 | 53 |
| sparse | #69 profile on | 186 | 20 | 87 | 51 |
| sparse | stock ntfs3 | 14 | 0 | 96 | 52 |
| dense | #69 control | 193 | 19 | 91 | 52 |
| dense | #69 profile on | 244 | 24 | 103 | 56 |
| dense | stock ntfs3 | 19 | 0 | 97 | 55 |

Guest diskstats service totals may overlap each other and are not additive
wall time. Both Road modes still write 1600 KiB, perform 73 cold flushes
and read 256 KiB during warm work. Stock writes 1536 KiB and performs 65
cold flushes, with zero warm read KiB in these repetitions. The gap is
not explained by payload bytes or count of flushes alone. Road's
first mount must still reconstruct/verify its registered selected
DATA vector (full selected file), in addition to the native metadata
and control checks; stock does not perform that particular proof.

## Was OPEN the promising repeated cost?

The initial profile showed about 38 ms total OPEN/guard, apparently
the single largest repeated non-census section. But the first fsync is
large for **both** drivers (roughly 38–56 ms individual observations).
To avoid optimizing the wrong operation, ran a single additional
matched triplet per fixture with first/active OPEN timers. These are
individual observations, not a significance claim.

| Fixture | Initial OPEN (1) | Active guard checks (63) | Whole OPEN | First fsync | Subsequent fsync p50 |
|---|---:|---:|---:|---:|---:|
| sparse | 37.30 | 1.94 | 39.20 | 54.21 | 2.25 |
| dense | 35.78 | 1.75 | 37.51 | 52.34 | 3.02 |

The approximately 36–37 ms first OPEN is a one-time event, whereas
all 63 repeated active guard checks together cost only 1.75–1.94 ms.
The split counters include a small extra observation overhead.
Removing even the entire active check would save around 2 ms and
would weaken exact live guard verification; replacing the copied
buffer comparison with another coherent comparator cannot save more
than that time. **Do not remove it.** First-sync time also includes
backend behavior; the runner writes the generated regular seed with
buffered host file I/O before launching the VM and does not explicitly
pre-sync it. That may contribute to an initial flush outlier, but
was not separately measured. The post-first statistics make this
uncertainty visible, not a claimed driver speedup.

## Decision and architectural boundary

* The largest dense-specific cost is still full native census
  (~60 ms). #70 establishes why a valid writer/open claim is not
  sufficient to prove a reusable exact live certificate; no provider
  with the required guarantee exists in this lab. Do not remove it.
* The remaining repeatable CPU costs are distributed among large
  zeroed scratch allocation (~20 ms), window selection/proof
  (~19–20 ms), expected FILE (~14 ms) and other smaller work. The
  actual future-parser and checkpoint reconstruction counters are
  **not** large after #67 (~1 ms and ~0.6 ms). Further prefix/run-index
  optimizations or avoiding zeroing unneeded workspace must preserve
  all exact capacity, canonical bytes, malformed inputs and lifetime;
  even dropping all measured allocation+planning+expected+census
  time cannot close the gap in this illustrative subtraction:
  sparse 165.95 ms vs stock 139.40 ms,
  dense 208.59 vs 143.41 ms.
  This subtraction of independent medians is not a measured result
  or a formal lower bound. No such bypass was implemented.
* Serial read-old -> selected DATA completion -> replicated D completion
  -> persistence fence is significant even after #68 grouping.
  Its required ordering, exact proofs and H/C/guard boundaries cannot
  be treated as interchangeable waits or deleted for a benchmark.
  Neither one-fence count nor identical KiB proves equal cost.
* There is no single repeated operation left with a demonstrated
  large, removable cost under the present contract. Avoid another
  series of small ablations. The next design should be a distinct
  ordinary NTFS write architecture: normal in-place data overwrite
  with native metadata consistency and durable acknowledged fsync,
  explicitly separate from strict exact OLD/NEW recovery and
  conditional Witness-S. A production default or silent downgrade is
  not proposed here.

## Functional checks and scope

18/18 main paired runs + 6/6 targeted OPEN split runs completed.
16/16 Road whole-image exact oracles, 24/24 independent native readonly
boots and native stream/bitmap checks, 16/16 unchanged clean Road
reopens. Every measured Road run retains 64 full-input cache hits with
exact canonical coverage (5,571,200 sparse / 72,688,256 dense bytes;
1,088 / 17,472 live native blocks). No actual atomic capability is
present (virtio 0/0); no new recovery or production behavior is claimed.
No faults, interrupted writes or real media were exercised.
