# RTL5: separate content and layout generations with native SI

Ordinary guest-only research, building from RTJ4 (#56). The complete nine paired ordinary native cases and five retained wider S regressions have passed. No deployment.

## Identity and ordering

The previous #34 compact layout study separated native layout and content
but did not publish native SI times. Its F could avoid *all* native FILE HOME.
Here content epoch still advances on every S or F, is used as target FILE
USN input, and binds the prior/next data CRC vector and content-time rank.
A distinct layout counter advances by exactly one only after an accepted S
exchange. The reserve FILE's native USN uses the layout counter, not content.
The target SI mtime/ctime remains native and current on every ordinary ACK.

The new tag family RTL5GEN1/MD01/HD01/CK01 deliberately rejects RTJ4 media.
H, D and C carry current layout count at byte 1648; D also carries prior
and checkpoint layout at 1656/1664. Each is part of the full canonical
record CRC and pair ordering. Validity checks enforce 0 <= layout <=
content, no layout advance for F, exactly one for S, identical relative
coordinate masks when layout generation unchanged, base/prior bounds
and matching D predecessor/H/C references. Zero layout means immutable
origin coordinates and preserves the exact initial encoded reserve FILE.
No heuristic current-MFT layout inference or unchecked future fallback.

The Rust native builder still validates both seed owners; target
generation is content, reserve generation is layout. It constructs
both exact future raw FILE records including native SI and USA. During
native HOME it skips a 4-KiB group only if the entire reconstructed
checkpoint and future physical images are identical *and* current
native bytes equal that entire group. If target and reserve share a
group, the group must still be written for target SI. If they occupy
separate groups, an ordinary F may omit the unchanged reserve group.
The full native postimage and all neighbors are checked after HOME.

Every selected F still drains older pending S, writes OLD+NEW DATA WAL,
fences, publishes one D, fences, writes native DATA HOME, fences, writes
changed native FILE groups, fences and checks the full native HOME,
then publishes C and fences before acknowledgment. C includes content
and layout. No reduced ordering or removal of target SI persistence;
unclosed selected F remains unsupported. Ordinary S semantics, bounds
and checkpoint depth otherwise retained.

Reproduce with layout.py --out a fresh module source tree plus #56
multi.py --out an independent baseline, build both with the pinned Arch
7.3.8 kernel/Rust ABI, then matched.py --base-module <RTJ4 .ko>
--s-module <RTL5 .ko>. The matched runner uses byte-identical initial
native files/LCNs and jobs, changes only the private control registration
and tags in RTL5, alternates run order, verifies exact independent native
postimage and stock read-only reopen. It reads /proc/diskstats guest
sectors written/flush operations through clean unmount and clocks fsync
separately. No real devices or interrupted-write claims.


## Exact paired ordinary evidence

Both guest modules built against the same distro ABI. RTJ4 SHA256
4d78553c986155b834cc7e548a4fb36a52fa491da3e15acdc98533d3656ca60d,
RTL5 c120398ddaefd1580974c9d0cc3be76807eca9083272ada8824abe38c5e16ad9.
Nine matched paired cases on two genuine 3/2 native target/reserve
extent arrangements: aligned 1537/47 shared FILE group and matched
777-byte partial EOF 4099/83 split-group. Each pair is cloned from a
byte-identical native image, only control tags/profile differ.
Mixed 1..4-block F and five-block S, including F across a real extent
boundary and later F over S-selected reserve origins; all-S; sixteen
four-block F-only operations (layout remains zero), with full initial
reserve FILE remaining *byte-identical*, even when the group also
contains changed target SI; 34-decision pressure with 17 S/17 F4 and
return to S; partial staged as well as borrowed source. The raw literal
model predicts content/layout, physical ownership, exact native FILE USA
and SI, D/H/C, WAL banks, DATA, reserve, bitmap, neighboring records and
all native HOME group writes/skips. Both variants match their individual
full 128 MiB postimages and each other's visible logical DATA digests.
Kernel realtime ticks may vary subsecond across separate QEMU runs:
the model independently uses the observed, exactly checked native SI
at each write and cold reopen, with identical requested clock steps.

Guest sectors written converted to KiB, from before first mount through
every ordinary clean unmount (including native C and guard); guest flush
completions. Fsync sum is separately timed in the guest. The full warm
interval also includes our mandatory post-ACK whole-file readback, not
pure writing throughput. Only one pair per row here; do not infer a
statistically established speedup.

| case | MFT groups RTJ4→RTL5 | KiB written RTJ4→RTL5 | flushes both | sum fsync ms RTJ4→RTL5 |
|---|---:|---:|---:|---:|
| 0-mixed | 8→8 | 472→472 | 51 | 57.50→60.53 |
| 0-s | 2→2 | 248→248 | 32 | 49.88→47.26 |
| 0-fixed-only | 16→16 | 1152→1152 | 92 | 112.69→107.68 |
| 0-pressure | 21→21 | 1676→1676 | 139 | 189.09→211.72 |
| 1-mixed | 16→9 | 504→476 | 51 | 64.17→70.33 |
| 1-s | 4→4 | 256→256 | 32 | 46.04→48.47 |
| 1-fixed-only | 32→16 | 1216→1152 | 92 | 110.67→131.26 |
| 1-pressure | 40→23 | 1744→1676 | 137 | 259.96→322.05 |
| 1-staged | 16→9 | 504→476 | 51 | 81.52→76.69 |

Exactly one 4-KiB guest native write disappears per skipped split group,
all recorded write-sector deltas match the independently predicted group
skip count. Shared groups still write for target SI; all-S unchanged.
No flush savings because target SI must be durable. F-only split volume
1216→1152 KiB (5.26% fewer total guest bytes); pressure split
1744→1676 KiB (3.90% fewer). Time is mixed and often worse, not a
general performance win. This differs legitimately from #34's older
no-native-SI prototype, which eliminated both native records and a
fence. The new path preserves native content times and ordering.

We also re-ran five exact S-only native regressions with RTL5,
including the genuine 2047-page partial EOF S window. No truncation of
large buffered S, no growth claim. Together: 23 exact synthetic volumes,
320 ordinary pwrite / 300 fsync, 92 Road mount cycles and 23 stock
ntfs3 read-only reopens. All tests are ordinary, no interruption tests.


## Repeated split-group comparisons

Two additional ordinary matched pairs each for fixed-only and pressure,
with reversed order on the second trial. These eight full native images
and independent stock reopens all pass. Each timing/byte pair below is
from its own matched seed; no cross-build unpaired comparisons.

| case | total KiB / flush RTJ4→RTL5 | triplicate fsync-sum ms RTJ4→RTL5 | median fsync ms RTJ4→RTL5 |
|---|---|---|---|
| 1-fixed-only | 1216→1152 / 92→92 | 110.67→131.26, 118.77→101.49, 152.49→128.45 | 118.77→128.45 |
| 1-pressure | 1744→1676 / 137→137 | 259.96→322.05, 248.94→239.95, 270.14→268.77 | 259.96→268.77 |

The byte reduction and unchanged flush count reproduce in all three
paired trials. Timing pairs vary in sign; no reliable acceleration.
Across nine main matched pairs, four repeated pairs, and five retained
S-only volumes: 31 exact 128 MiB postimages, 520 normal pwrite/500 fsync,
124 Road mount cycles and 31 stock read-only reopens.
