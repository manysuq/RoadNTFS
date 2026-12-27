# One-copy whole-extent replacement: laboratory feasibility only

**Question.** Does full-data recovery necessarily write 16 MiB twice? With fixed physical home blocks and an independently persistable redo image, yes for this workload's worst-case high-entropy postimage. Here the premise changes: retain old physical data and make newly written blocks become the new ordinary NTFS home by publishing **ownership**, not copying the new contents into the old home.

**Scope.** Exactly two dedicated, preallocated ordinary files on a disposable volume, identical aligned initialized lengths, one nonresident uncompressed, nonsparse, unnamed DATA run apiece, no attribute lists or record growth. The second file is a private scratch reservation. The replacement covers the entire target. Anything else needs a different path. This is not a full journaling implementation; do not install or mount it on a host. Never expose the scratch file as user data: before selection it may reveal uncommitted new bytes, and after selection it owns the old target. This changes physical layout. It cannot replace a fixed-home/in-place policy without an explicit design decision.

## Independent tests in this directory

* `python3 -B ownership_swap_fixture.py` creates and automatically discards its own 128 MiB regular image. No device input, FUSE, mounted filesystem or elevated system privileges. Dependencies on PATH: mkntfs, ntfscp, ntfsinfo, ntfscat; tested with Debian ntfs-3g 2022.10.3. It reads boot geometry and the MFT mapping and two file records, enforces constraints, preserves update-sequence fixups and all non-mapping record bytes. It writes deterministic, distinct high-entropy data once into the shadow run (16,777,216 bytes). The two FILE-record homes require 2,048 bytes total, not a second 16 MiB payload. This number **excludes** the proposed journal, headers/certificates, physical-sector rounding, and any readback cost.
* For **16** possible old/new combinations of four 512-byte MFT sectors, replay from a *supplied, trusted* postimage decision repaired the homes. Independent ntfscat returned exact new target and exact old data via the now-reserved file, **32** reads, and the volume allocation bitmap was unchanged. These 16 are sector subsets, not simulated partial bytes or real power loss. This test is intentionally not an admission/commit/ACK test. It does not show ntfs3, Windows, guest mount, or kernel performance.
* `python3 -B crash_model.py` is a separate bounded protocol oracle, not the Rust driver or an on-image ledger. Over three alternating ownership cycles, two payload cells, two descriptor fragments, four home sectors and two replicas per decision generation, it enumerated **540** phase cuts and **24,300** recovery recuts (counting generated histories, not unique states). Each independently modeled sector may have old/new/torn contents within a phase; torn contents are recognized, barriers are reliable. Unacknowledged writes may recover all old or all new; after both ACTIVE records are stable, recovery must select all new. **1,080** post-ACK single-selector checksum faults plus 12 selected data/descriptor corruptions and three independently disallowed owner pairs were exercised. An undetected integrity error or a lying flush is outside the model. Hashes in the protocol oracle are abstract equality, not a disk codec. No elapsed-time measurement.
* Negative controls: trusting a warm but not yet stable CLEAN while recycling the old arena can destroy the last selected descriptor. Losing the only post-ACK selector replica can yield a seemingly valid stale CLEAN if the older slot remains valid. Model uses two copies per generation in alternating banks, under a single bad selector sector assumption. This is not a substitute for an independent owner/map proof. The first ordering edge protects DATA + descriptor; the second protects both ACTIVE decisions. Full clean/native drainage adds two more (homes then CLEAN). New use after a warm attach must first stabilize the selected decision and recover before recycling anything.
* Comparison with generic arena: both paths need ordering, not just CRC. For a qualifying fully overwritten 16 MiB file the proposal reduces ideal data write volume from 32 to 16 MiB, at cost of two MFT record rewrites, decision/descriptor I/O, scratch capacity, and possibly a full read verification. Nothing here proves faster fsync.

## Additional real-image decision test

`python3 -B on_image_decision.py` adds a preallocated private 16 KiB control file to a fresh, separate NTFS fixture. The image now contains the descriptor, payload digest, two independent 512-byte copies per ACTIVE/CLEAN generation and immutable initial FILE templates. Each simulated restart closes the file and opens a new reader. Its external immutable seed pins record identities/locations, the control offset, volume boot digest and original template hashes; it contains **no** current disk decision, desired data, or last generation. Recovery derives only the permitted metadata postimages from that anchor and the selected generation, verifies the whole selected payload before writing either record, and uses no target addresses from the mutable descriptor. It guards warm reuse with `fsync` and conservatively rewrites/re-flushes both latest CLEAN copies before each stage. The laboratory path therefore includes extra guard/repair I/O, not only the four publishing/draining fences. Native read is *after* private recovery/clean drain, not a claim that foreign drivers understand ACTIVE.

Observed with the same Debian ntfs-3g tooling: 48 first-generation scenarios (all 16 old/new MFT-sector subsets × either intact replicas or each possible single ACTIVE replica corrupted), **96 independent ntfscat byte checks**, bitmap unchanged; fresh decision read, repeated recovery idempotence; an unselected prepared update stayed invisible; second generation switched back to the original physical range with correct ordinary NTFS contents. Actual DATA corruption, descriptor corruption, and a coherent recomputed but disallowed replacement of the pair of metadata images all refused before either HOME changed. Writes counted as *logical prototype* ranges per full epoch: 16 MiB new payload, 4 KiB descriptor, 2 KiB dual ACTIVE+CLEAN, 2 KiB MFT HOME; extra 1 KiB CLEAN replica repair and full payload readback. The filename-bound external fixture anchor, test's exclusive ownership of all three files, 512-byte logical sectors, no concurrent writers and host `fsync` are deliberate constraints. These are explicit mutations of a regular file, **not** tests of hardware power loss, QEMU, ntfs3, Windows or the production kernel driver. No measured latency/throughput.

## Native Linux guest clean-handoff gate

`python3 -B guest_native_read.py` runs a **real upstream ntfs3** read-only mount of the clean image in an isolated one-vCPU QEMU/TCG guest. The experiment’s Python codec stages and selects a complete 16 MiB overwrite on the cloud host’s synthetic file, closes it, reopens it without a current-decision hint, and drains its two recovered MFT records. The guest then reads both the new target and the old target content through the scratch name (32 MiB total) byte-for-byte against a separate initramfs oracle, including EOF; the image SHA-256 was unchanged by the guest. Observed `SWAP_NTFS3_READONLY=PASS` on Arch Linux 7.3.8-arch1-1 with QEMU 10.0.13 on TCG. The guest never writes or runs RoadNTFS, contains no network adapter, and does not have keys or disk access outside its disposable read-only regular image. Required SDK configuration is documented in the script. This qualifies **native Linux clean handoff**, not kernel commit timing, Windows compatibility, or durability on physical power loss.

## Partial-range ownership exchange (separate feasibility result)

`python3 -B partial_pairs.py` toggles which file owns just the modified VCN interval of an equal-size preallocation. For six aligned updates including an overlap and the final cluster of a 16 MiB file, data writes totaled **544 KiB**, not six full-file copies. After testing 16 old/new MFT-sector subsets per step, 192 independent full-file byte comparisons confirmed new target and complementary old scratch contents, with unchanged `$Bitmap`. The bounded map builder permits growth of the final unnamed DATA attribute only into existing zero spare FILE-record bytes; no attribute lists, extension records or allocation changes. It must reserve space for **both** postimages before touching scratch. This runner supplies a trusted decision: the existing whole-file on-image commit protocol does **not** yet cover these partial updates. Native testing caught a genuine compatibility detail: 200 clusters must be encoded as positive `c8 00` to work with ntfs-3g; merely round-tripping an unsigned one-byte length through the local parser was insufficient.

This path cannot be applied indiscriminately. With this 4,096-cluster paired fixture and current MFT records, 128 sequential 128-KiB toggles stayed at <=2 runs, and 500 random 4-KiB writes in a small hot area peaked at 26. Dispersed seeded random 4-KiB writes hit the local record cap at request 77 (146 requested runs); an every-other-cluster sequence hit it at request 74. These numbers characterize **one layout**, not NTFS-wide limits. Once either record is full, fall back before the write or consolidate under a separately proven protocol. The capacity study is computation of proposed runlists on the actual fixture templates, not a timed I/O workload. No foreground or end-to-end speed claim.

## Qualification blockers before a driver experiment

1. Anchor the scratch/target owner identities, sequence numbers and sector locations independently of the untrusted redo targets. Validate both proposed FILE postimages (including their USA and unaltered metadata) and reassess volume geometry. Do not repair based on arbitrary locator addresses from a descriptor.
2. Enforce an inaccessible, exclusive reservation across renames, hard links, open mappings, alternate streams, backup/restore and native handoff. Refuse unqualified records and require clean drain before any other driver can access the volume. There is intentionally no Windows-native replay of this private log, and crash-time native mount of half-swapped ownership can alias a range and leak or corrupt data.
3. Prove sector-sharing safety on 4Kn/512e and never overwrite adjacent live MFT records via an unguarded page RMW. Preserve the actual file's timestamp/size semantics, valid-data length and EOF, handle in-flight callers, stale extent mappings / pages and old reader lifetime before recycling either run. The two-file swap is not atomic to unrelated readers without this serialization.
4. Port the bounded on-image prototype and independent witness validation into a qualified guest path; fail selected-corruption tests before writing HOME; examine one latent sector failure separately from an interrupted in-flight write. Only support the exact class of failures that actual tests demonstrate.
5. The native read-only guest handoff above is only one gate. Next, exercise the actual RoadNTFS write/fsync and injected crashes inside a guest before considering integration. Same-seed read/accept/fsync/clean-drain costs vs generic arena and ntfs3; measure actual submitted sectors, flushes, MFT RMW and recovery costs separately. If it needs a whole-file readback in the hot path, price it honestly. This is not efficient for a small partial overwrite: use a proven fallback until there is independent extent-level ownership machinery.

## Kernel VFS ownership laboratory (new phase)

See [KERNEL_DESIGN.md](KERNEL_DESIGN.md) and `guest_swap_gate.py`. This is a
**separate, fixture-bound QEMU kernel build**, not an enabled mount mode.
The build script copies the real RoadNTFS source and injects a temporary
handler only into that disposable copy. It exercises the actual VFS
whole-file write/fsync, Rust parser-cache publication, live retained file
descriptors, hidden reservation and 4 KiB MFT group replay. It generates
both same-physical-MFT-block and distinct-block layouts, uses a 512e
virtual drive, and verifies raw wire, complete groups, unrelated image
bytes, native allocation bitmap and stock ntfs3 clean read-only handoff.
It is intentionally synchronous and narrowly scoped; no performance
claim, generic write support, unrestricted buffered-WB concurrency,
physical-device safety, Windows replay or protection from forced foreign
mount while ACTIVE.

Run with matching guest kernel modules and build headers as described in
`guest_native_read.py`, plus `RK_SWAP_RUSTC` and `RK_SWAP_PAHOLE` pointing
to matching supported compilers/tools. The private laboratory SDK used
Arch Linux 7.3.8-arch1-1 headers, rustc 1.100.1, QEMU 10.0.13 TCG and
Debian ntfs-3g utilities. No input image is accepted; the runner creates
and discards only its own regular files.

The independent post-image source oracle, partial-range proof and
bounded crash-model above remain distinct evidence; never infer that
passing one proves the others.

**Observed strengthened guest result:** matching Arch 7.3.8-arch1-1,
rustc 1.100.1, QEMU 10.0.13 TCG, 512-byte logical / 4096-byte physical
virtual block size, both layouts exited successfully. Dynamic Rust
MFT group locations, reciprocal mappings and USA matched the independent
Python wire template byte-for-byte before every live transaction. In the
two clean runs: four actual full-file VFS `pwrite(16 MiB)+fsync` successes,
26 full concurrent reader syscalls in addition to retained-FD pre/post
checks and advisory DONTNEED/re-read, exact raw bystanders and allocation
bitmap, and two independent stock ntfs3 read-only guest handoffs
(32 MiB exact per guest, both target and reserved owner, no image writes).

* Six real QEMU terminations per layout, including before ACTIVE, after
  ACTIVE fence, after the first complete HOME write, after HOME fence,
  after CLEAN, and after a successful userspace VFS fsync ACK. Raw media
  oracle proved DATA and both selector copies, group ordering and exact
  bystanders at each primary cut before private cold remount.
* Two additional real terminations during recovery immediately after
  restoring the first physical HOME group; the next fresh read recovered
  again. Fourteen QEMU kills total, not fourteen physical power failures.
* Two explicit 512-byte old/new HOME sector mixtures recovered using
  the previously persisted real ACTIVE decision, not a supplied decision.
* Four one-replica losses (one ACTIVE and one post-ACK CLEAN per layout).
  Four selected payload/bystander corruption cases rejected at the
  expected kernel check, `-EUCLEAN`, with SHA-256 of the entire image
  unchanged by the refused guest. These are bounded corruption cases,
  not a guarantee of correction of arbitrary torn bytes or hardware
  transport errors after submission.

After those qualification gates, a separate clean run with the identical
qualified **split-group kernel** and a guest-only `/proc/diskstats` reader
measured exactly **32,832 written 512-byte sectors** per 16 MiB
`pwrite+fsync`, in both consecutive epochs: **16.03125 MiB** at the
virtual block device including both 4 KiB MFT HOME groups and six 4 KiB
selector writes/repair (not merely counting user bytes). Independent raw
groups, native file views and bitmap checks again passed. The same
instrumentation is included in the runner for future reproduction;
the predicted one-group count is 32,824 sectors but was not separately
measured with that guest accounting instrumentation in this run.
These are virtual block write counts, **not latency/throughput**, NAND
write amplification or equal timestamp/namespace policy to ntfs3.
