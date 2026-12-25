# Ordinary first-write proof and journal-cost diagnostic

**Diagnostic only**: independent local branch of verified
`c395c27`. No candidate performance implementation, no policy/durability
change, no production module merge. The only Rust/C modifications
measure elapsed times and report phase counters on the private guest's
kernel ring; the diagnostic guest drains these after timed operations.
The exact ordinary writer candidate remains in the separate unchanged
data-read branch.

## Question and method

After the measured fragmented target grouping and exact old-image read
grouping, a remaining first-write cost could have been ordinary
`verify_write_mapping`, which still does a monotonic per-record MFT
scan and re-reads $Bitmap for each target physical run. We already have
a previously checked grouped MFT reader for metadata auditing, and could
reuse that plus a locally cached bitmap record in an ordinary locked
verification. Test whether this is substantial enough to pursue, before
any changes to checking or caching.

Same normal synthetic 128 KiB fully initialized file, independently
stock-native prepared 1/4/16/32 run layouts, raw ownership and exact
native remount checks after every sample, actual Arch 7.3.8-arch1-1 QEMU
TCG 2 vCPU/768 MiB cores 8–9, cache=none. Both prior explicit grouping
flags active in the diagnostic module. First and repeat O_DSYNC pwrite
plus fsync/syncfs, same FD; diagnostic phases are elapsed inclusive
measurements, not a new speed comparison against stock. Timings with
instrumentation should not be combined with noninstrumented performance
results.

Initial 12 samples independently verified, but normal INFO diagnostic
lines were suppressed by the guest console loglevel, so those timings
were not used to infer stage durations. Eight subsequent stage profile
samples (two per layout) printed the live first-write phase boundaries
on guest serial and passed all raw/native checks. Another diagnostic
attempt printing all journal stages directly caused interleaved printk
and guest timing text, so that attempt's incomplete CSV and logs were
kept separately and not used for conclusions. The final diagnostic
reads nonblocking /dev/kmsg **after** each measured operation, isolating
mount, first and repeat phase reports without interleaving timed stdout;
eight further independently verified samples (two per layout) completed.
All diagnostic binaries and logs preserved locally.

## What the proof actually costs

Eight live first-write observations, two for each physical layout.
A prior cold journal proof occurs during mount (before the timed
ordinary write); do not conflate these.

| Physical runs | Local map/SI check ms | MFT scan ms | Bitmap check ms | Whole ordinary proof ms | MFT record slots / bitmap calls |
|---:|---:|---:|---:|---:|---:|
| 1 | 0.289 | 1.186 | 0.188 | 1.662 | 1152 / 1 |
| 4 | 0.317 | 1.262 | 0.197 | 1.776 | 1152 / 4 |
| 16 | 0.316 | 1.249 | 0.256 | 1.821 | 1152 / 16 |
| 32 | 0.304 | 1.162 | 0.300 | 1.766 | 1152 / 32 |

The full ordinary proof takes only 1.66–1.82 ms in these samples, and
1.73–1.89 ms in the final diagnostic ring run. It is not the previously
suspected major remaining bottleneck. Even eliminating the **entire**
proof (not allowable) would bound first-write improvement by approximately
7% in this workload; safely removing only duplicate metadata reads could
save a fraction of that. The preceding metadata-only grouped audit
had a modest/no robust end-to-end effect as well. A cold initial journal
mount proof's per-record scan took ~30–35 ms, but occurs before the
ordinary timed workload, and is not a measured ordinary-file bottleneck.
This experiment does not assert all future large-volume or workloads
with much larger MFTs behave identically.

No new local-proof-reuse candidate is implemented: insufficient evidence
for a substantial ordinary workload improvement. Do not conflate the
measured whole-stage upper bound with an actual A/B of an unimplemented
candidate. Existing ordinary mapping verification, per-record and volume
bitmap checks, ownership, durability and recovery remain unchanged.

## Remaining journal stages

Final ring-drained diagnostic phase medians (two samples each).
Columns below are journal-internal milliseconds, excluding verification
and user-level fsync/syncfs outside the transaction.

| Runs | Phase | Header/new CRC | Old capture/CRC | Old payload write+flush | Publish PREPARED | Targets+flush | Publish CLEAN |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 1 | First | 1.030 | 2.051 | 7.834 | 3.022 | 2.374 | 2.332 |
| 1 | Repeat | 0.590 | 0.644 | 2.588 | 2.201 | 1.999 | 2.174 |
| 4 | First | 0.987 | 2.035 | 6.955 | 2.736 | 3.121 | 2.311 |
| 4 | Repeat | 0.623 | 0.597 | 2.126 | 2.192 | 2.623 | 2.238 |
| 16 | First | 1.079 | 2.567 | 7.211 | 2.883 | 3.333 | 2.285 |
| 16 | Repeat | 0.571 | 0.749 | 2.157 | 2.182 | 2.723 | 2.176 |
| 32 | First | 1.092 | 2.418 | 7.780 | 2.738 | 3.811 | 2.341 |
| 32 | Repeat | 0.562 | 0.748 | 2.463 | 2.338 | 2.697 | 2.175 |

| Runs | Repeat journal internal total ms | Repeat measured pwrite+fsync+syncfs ms |
|---:|---:|---:|
| 1 | 10.196 | 11.001 |
| 4 | 10.398 | 11.202 |
| 16 | 10.558 | 11.454 |
| 32 | 10.983 | 11.784 |

Thus the journal itself accounts for approximately 92–94% of the
repeat end-to-end latency in these diagnostics. Across all eight warm
operations, per-stage medians are 0.574, 0.665, 2.340, 2.194, 2.636,
2.181 ms, respectively. Total journal median 10.499 ms. The major
repeat expense is the existing durable phases, not remaining ordinary
metadata read calls. The first-write old-log stage (6.955–7.834 ms in
this diagnostic) is already a bounded contiguous grouped write followed
by its required flush; the extra first-write cost could involve cold
cache/buffer initialization or host regular-file copy-on-write, not proved
by these observations. No benchmark-specific prewarming or fsync/barrier
skipping was implemented.

The private undo model writes the full old image and full new targets,
with four internal durable phase flushes, then user-level durability
calls. Previously measured actual stock kernel ntfs3 uses fewer sectors
and completed flush requests for the same user API workload; it does not
provide this identical private data-undo guarantee. The remaining major
repeat speed difference cannot responsibly be advertised as removable
by local code tuning. A substantially different transaction/recovery
architecture would require independent justification and verification;
do not weaken existing durability or make a native NTFS $LogFile claim.

## Artifacts

Full exact raw/native diagnostic results:
`results/writeproof-stage-profile.{csv,txt}` and
`results/writeproof-journal-profile.{csv,txt}`. Original guest logs,
including initial quiet and interleaved attempt, and all diagnostic
module binaries in local tmp. SHA-256 manifest
`results/writeproof-diagnostic-binaries.sha256`. There is no new runtime
feature and **no candidate branch merge**. Keep the separately verified
data-read candidate intact. All images were private disposable
regular files in QEMU (no host mount, user disk, or system changes).
