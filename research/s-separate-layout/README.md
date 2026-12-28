# RTL5: separate content and layout generations with native SI

Ordinary guest-only research, building from RTJ4 (#56). Initial matched
native cases have passed; full qualification is in progress. No deployment.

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
