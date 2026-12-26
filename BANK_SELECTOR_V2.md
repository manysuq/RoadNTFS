# Experimental strict whole-file bank selector v2

Separate experimental binary, not a production/general NTFS writer. Original
repositories and qualified packed v1 remain untouched. No host device I/O,
host mount, module load or install; all actual changes in disposable regular
64MiB NTFS images driven by the same QEMU Linux 7.3.8 test guest. User-visible
entry point is real O_DSYNC pwrite, fsync/syncfs, unmount and native ntfs3.
No claim of real power-cut hardware performance, Windows $LogFile recovery,
or arbitrary newest-witness loss/corruption protection.

## Protocol and safety

Explicit experimental_redo_async[_init],experimental_redo_epoch,
experimental_redo_packed,experimental_redo_bank,experimental_redo_commit_fence,
experimental_redo_batch_payload only. Conflicting queue/fusion/overlap/log BIO
etc refused. Bank-only binary rejects old redo formats nonzero and vice versa;
default reserved-anchor guard retained. Fixed ordinary 128KiB file only, first
write must bind complete file and exact protected owner+MFT generation+mapping.
Other/disjoint owners, initial partial, resize/append/mmap etc explicitly
refused. Subsequent in-range partial RMW uses selected complete overlay; no
unsupported fallback into another live format.

Preserve prior 274-block anchor; 68 blocks used, remaining 206 untouched.
2 fixed alternate independent 4KiB selectors; each bank has one rich 4KiB
descriptor and 32×4KiB complete DATA. Descriptor and DATA share one checked
33-block completion batch, then FF; separate minimal selector holds exact
generation/slot and descriptor fingerprint, then FF. Only successful second
FF publishes live state/ACK. No intermediate HOME, ring-tail, worker or prior
bank reuse before durable selector. Monotonic adjacent generations, leave
headroom for final clean. Valid selected selector+bad/missing descriptor
or DATA refuses mount; valid old stale descriptor/data need not survive
inactive-bank overwrite. Latest selector seal corruption indistinguishable
from torn terminal as prior strict redo; no broader claim. Prior inline
draft never loaded; corrected v2 deliberately separate rich descriptor and
selector. Explicit initialized/fixed array copy avoids post-ACK panic.

Warm reopen validates selected descriptor and all DATA and exact native
mapping+allocation before any HOME. Stabilize selected selector first even
if selected CLEAN; then validate postimages, write all HOME, FF, alternate
clean selector FF. Native clean handoff leaves target mapping unchanged and
does not replay stale bank on later native writes. Native automatic dirty
private recovery is NOT provided, exactly like prior private redo.

## Proof

Core 4710a73; kernel normal SHA
3d0657bd03a2372c5565de232728b94bc13c88feb6c220f0cfcda2602ca1002b;
clean Kbuild without warnings (initial weaker draft and objtool warning
never loaded), full 164 model tests PASS + 2 historical ignored, including
216 append cuts +216 recovery recuts and selected/stale independent CRC.
Separate independent model ~/projects/roadntfs-bank-selector-model
03f20e4 (README e6d1324) 7/7+clippy, 2650 arbitrary independent torn
descriptor+data cuts, 73 HOME/clean recuts. No one-barrier claims.

Actual suite tmp/redo-bank-v2-suite-32-dwjb7koy, tmp/bank-v2-full.log PASS
38 retained stages: initial option gating, complete two ACK and partial
crossing cut raw old HOME; exact [264,8,264,8] sectors and FF0×4. 42 complete
full/partial operations, one final clean, other equal-sized owner rejected
without latch. Selected DATA/descriptor corruption and descriptor reseal
refused unchanged, stale descriptor/DATA ignored. Reciprocal v1 format
refusal, native external write followed by byte-exact clean bank reopen.
Second append payload, selector, pre-FF, post-FF failures before ACK preserve
prior or complete unacked new; exact native recovery. Final HOME, clean
selector WRITE, clean FF errors after ACK; native exact. Warm selected active
replay first FF before HOME; warm selected CLEAN FF before reuse. No hidden
fall back or split. Independent peer literal raw verifier PASS
(~/projects/rust-ntfs-kernel-packed-buffered-wide/tmp/verify-bank-peer.py
and .log). Source, raw non-anchor bytes, exact native owner/map/allocation,
selected fingerprint/CRC checked independently.

## Qualified O_DSYNC-only high entropy comparison

Same existing persistent phase/guest source and synthetic source seed SHA,
layout 1 and 32 native runs, randomized six paired rounds, one original
128KiB caller, first/warm and 16 sustained full writes, final close/unmount
drain included. Native and packed v1 exact source bytes/layout. Native
ordinary metadata changes allowed but allocations, bytes and reserved
anchor exact. Strict modes all raw non-anchor bytes exact. Same guest QEMU
cache=none host Btrfs, compression caveat and no real-disk throughput claim.
Smoke6 diagnostic excluded. Qualified 36/36 exact, all rows preserved in
tmp/bank-dsync-bench-suite-isxojlou/matrix.csv SHA
9cae938b3b8b93de7377dc82dc4c667f0cc86da69d61c86559bdabae8dd8ff4d.
Reference v1 normal SHA231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632.

| Medians (ms except counts) | 1 run packed / bank / native | 32 runs packed / bank / native |
|---|---:|---:|
| Warm call total | 6.289 / 6.780 / 3.691 | 6.306 / 6.832 / 4.647 |
| Sustained including drain | 127.830 / 118.734 / 58.615 | 129.814 / 122.280 / 76.955 |
| Sustained ACK p95 | 9.146 / 6.993 / 3.361 | 10.459 / 6.742 / 4.489 |
| Sustained write I/Os | 92 / 68 / 65 | 185 / 99 / 561 |
| Sustained sectors | 5144 / 4616 / 4352 | 5144 / 4616 / 4352 |
| Sustained FF | 38 / 34 / 17 | 38 / 34 / 17 |

Paired bank/packed sustained median .931/.945 (12/12 wins); ACK p95
.768/.651 (11/12 wins); warm total 1.071/1.091 (0/12 wins).
Bank/native sustained 2.047/1.595 (0/12 wins); p95 2.174/1.488;
warm1.854/1.470. Real modest sustained reduction and shorter tails, but
same fundamental two dependent stable edges per strict commit, native
one. No parity and no promotion into general final candidate. Fixed
hot-range limitation and warm latency cost outweigh using as default.

Next research separate COW immutable overlay root model: 2 independent
witnesses +272 pool, up to224 live data entries, immutable CRC-bound
map pages; allocate only complement of current selected reachable
closure, new DATA+map FF, root witness FF, old-only pages become reusable
without separate retire. True partial hot-set (new changed blocks only),
mixed owners with exact mapping proof, bounded no-fit verified HOME
drain. Same serial two-edge bound, no adoption until rigorous crash
proof and measured benefit. No silent weaker one-barrier mode.
