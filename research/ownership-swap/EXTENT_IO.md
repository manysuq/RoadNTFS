# Inactive extent transport experiment

Scope: generated 16 MiB contiguous scratch file in the existing synthetic ownership-exchange kernel. Not a generic block writer, clean-volume registration mechanism or production/Windows driver. The existing per-transaction Rust validation, reader lock, two-owner mapping proof, bitmap, independent target/reservation identities and finite epoch checks still precede staging.

Prior 128 KiB plug: 128 serial completion groups per overwrite and 143 guest block writes (vs 4,111 in the old 4 KiB loop). An independent traced guest found ~459 ms across 256 calls to the bounded submission path during two real overwrites. This experiment retains the exact application bytes and fencing scheme, but replaces serial staging with four 4 MiB windows. Each window constructs four up-to-1 MiB BIOs against the retained, immutable input allocation. It obtains all 1,024 cache references and locks in increasing order and validates each clean buffer and page shape before any submission. Submit all four, wait every callback, then refresh clean block-cache contents from the exact source. Allocation, source lifetime, lock admission, once-only release, memory pressure and queue splitting are real costs. No direct I/O against host devices.

State transitions:
* Unsupported cache/vector geometry before the first BIO in this window falls back only for this untouched window, using the older verified buffer-head plug. Never re-send a previously submitted window. Dirty buffers or incorrect range, owner, epoch, device size or write state are refusals, not quiet fallback.
* On a submitted BIO error: join every BIO, leave all cache blocks of this window invalid, latch the writer, never retry or publish ACTIVE. Physical scratch may be partially updated even though the previous user file remains intact.
* Only successful completion of all windows reaches the unchanged DATA persistence fence. ACTIVE and MFT HOME/CLEAN publication and their ordering are deliberately unchanged. No promise of zero-copy overall, in particular successful coherent-cache refresh does copy the immutable data into BHs.
* The fast path assumes a private mounted device, no raw concurrent readers/writers, fixed firmware and qualified 4 KiB/512 B geometry. It refuses already-uptodate or larger block-device folios for direct staging; no stale folio may remain after a failed direct submission. It cannot simply be transplanted into a production driver without reestablishing these conditions.

Actual independent error and fallback gates: block error at the first sector of the third DATA window returned EIO without ACK. Diagnostic confirmed all four submitted BIOs joined, old target/metadata/controls remained intact, private scratch was partial, and fresh cold replay independently validated original file and native bitmap. With real block-device folios prewarmed by a serial read inside the guest, both successive epochs used zero direct windows and four pre-I/O fallback windows each; full native file and MFT/bitmap comparison passed. No raw FD remained open when the writer ran. Cold normal gates require exactly four fast windows and zero fallbacks on both successive writes.

Reproduce: use guest_swap_batch_eio.py, guest_swap_gate.py, then guest_swap_timing.py --triples --control plug --pairs 6. The middle arm is the immutable pinned prior 128 KiB plug, not the 4 KiB original. Capture counters as well as durable pwrite+fsync and total drain, never fsync alone. All run on freshly constructed regular images in private QEMU, not user volumes. QEMU process cuts are not an unqualified device-power-loss claim.

## Completed six matched triples
18 independently verified, freshly booted runs. Rotated all six permutations. QEMU TCG, shared cloud CPU also used by a separate correctness experiment; guest timings are noisy. Do not extrapolate to physical hardware. Following are **medians of within-triple elapsed-time ratios**, not a ratio of unpaired bests.

| elapsed ratio | durable write 1 | durable write 2 | total with drain |
|---|---:|---:|---:|
| extent/native | 1.497× | 2.528× | 1.905× |
| extent/128 KiB plug | 0.930× | 0.830× | 0.791× |
| 128 KiB plug/native | 1.725× | 3.152× | 2.441× |

Guest block-device counters through each 16 MiB overwrite (requests/flushes exclude mount; distinct from sectors and NAND writes):
* ntfs3: [(32784, 32784, 0, 7, 7, 1, 1, 1, 1)] (sectors 1/2/drain, completed writes 1/2/drain, completed flushes 1/2/drain).
* Prior 128 KiB plug: [(32832, 32832, 0, 143, 143, 0, 7, 7, 0)] (sectors 1/2/drain, completed writes 1/2/drain, completed flushes 1/2/drain).
* Extent-window one-copy: [(32832, 32832, 0, 19, 19, 0, 7, 7, 0)] (sectors 1/2/drain, completed writes 1/2/drain, completed flushes 1/2/drain).

Raw guest milliseconds, boot/mount and correctness checks excluded.
| Triple | Driver | write1 | fsync1 | write2 | fsync2 | close+umount |
|---|---|---:|---:|---:|---:|---:|
| 1 | native | 116.886 | 117.574 | 80.261 | 42.918 | 23.743 |
| 1 | 128 KiB plug | 219.297 | 0.745 | 211.424 | 0.180 | 109.368 |
| 1 | extent | 213.023 | 1.649 | 241.999 | 0.276 | 73.030 |
| 2 | 128 KiB plug | 279.113 | 0.721 | 282.837 | 0.311 | 137.446 |
| 2 | extent | 254.382 | 0.683 | 240.342 | 0.436 | 49.359 |
| 2 | native | 141.638 | 35.670 | 93.649 | 58.280 | 62.546 |
| 3 | extent | 262.226 | 2.332 | 234.002 | 0.342 | 54.328 |
| 3 | native | 126.450 | 43.667 | 60.578 | 25.798 | 20.221 |
| 3 | 128 KiB plug | 330.073 | 1.108 | 499.049 | 0.254 | 137.237 |
| 4 | native | 153.184 | 45.200 | 77.134 | 31.481 | 17.498 |
| 4 | extent | 284.813 | 0.648 | 252.581 | 1.813 | 47.934 |
| 4 | 128 KiB plug | 333.511 | 0.915 | 438.987 | 0.369 | 126.176 |
| 5 | extent | 312.481 | 3.708 | 272.270 | 0.702 | 55.505 |
| 5 | 128 KiB plug | 245.604 | 0.848 | 208.885 | 0.238 | 74.250 |
| 5 | native | 102.992 | 29.748 | 61.054 | 31.527 | 19.306 |
| 6 | 128 KiB plug | 393.279 | 0.894 | 363.453 | 0.298 | 135.332 |
| 6 | native | 133.394 | 90.154 | 59.955 | 25.166 | 20.219 |
| 6 | extent | 373.378 | 0.794 | 293.918 | 0.349 | 49.806 |

Both experimental variants commit the data and redo-protected mapping before pwrite returns, unlike stock buffered ntfs3; comparing fsync alone would reverse the real conclusion. They also reserve old user data, do not implement general native metadata/timestamps, and do not support general mixed-mode inode mutation. The actual number of block requests fell without weakening the seven observed flushes.
