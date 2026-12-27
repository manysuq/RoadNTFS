# Cloud arena qualification: reproducible source handoff
This is a research branch, not a Linux host installation and not a production NTFS implementation.
The disposable guest is Linux 7.3.8-arch1-1 x86-64. The cloud host can be a different kernel;
use the matching guest kernel image and the matching stock guest NTFS3 module.
No host data disks, host filesystem mounts, passthrough, shared host folders or guest networking.
Run as an ordinary user. Do not copy test binaries into this source repository.

## Entry point
1. Build with guest headers, matching distro rustc and Kbuild: `make KDIR=/path/to/guest/build RUSTC=/path/to/matching/rustc`.
2. Set `RNTFS_KERNEL_IMAGE` (guest vmlinuz) and, when host and guest differ, `RNTFS_GUEST_NTFS3_DIR` (the guest's kernel/fs/ntfs3 directory).
3. From this checkout run `python3 scripts/arena-stream-seed.py`. This creates **one new synthetic 128 MiB regular file**, not a device.
   It verifies the 16 MiB DATA run, independent 4,116-block arena, and EOF slack in a second file. The reported seed path is the argument to the probes.
4. `python3 scripts/arena-cloud-probe.py --mode native tmp/arena-native-seed-.../volume.img` checks the native control.
   Modes `clean` and `cut` run the arena driver. The latter cuts QEMU at the guest's acknowledged fsync, before clean unmount, validates the selected payload and old HOME,
   then boots a fresh recovery guest. An unanticipated writeback split fails this specific full-epoch proof rather than being presented as success.
5. The test asserts the generated payload with an independent Python generator, the stock driver's read after drain,
   ntfscat, the bystander tail run including its slack, and the original seed hash. Acceptance, fsync and clean-drain timings are labeled separately.
   A single exact run is not a performance result.

## Fault model boundary
This initial gate tests a QEMU process cut on an otherwise readable synthetic backing file. Do not infer tolerance of a newly corrupted latest selector after its acknowledged fsync:
with one valid older clean selector and a now-checksum-invalid newly damaged active selector, that media fault can be indistinguishable from an interrupted publication.
Power-cut atomicity, deliberate media corruption, post-disconnect data retention, and Windows compatibility are distinct claims. No generic filesystem durability claim is made here.

## Transfer provenance
`source-refs.tsv` links the source tips on the original machine to this private, filtered source-only history.
Disk images (including a tracked synthetic sparse fixture), binary modules, build output directories, raw logs, and local paths were not transferred.
The original unmodified histories stay on their original computer. This repository contains committed project states, not uncommitted side experiments.
The sparse legacy fixture is not needed by this arena probe. The default `main` is the original baseline, not a merge of every experimental branch.

## Measured cloud baseline (single guest, TCG, no KVM)
Ordinary buffered O_RDWR, one 16 MiB contiguous overwrite in 128 × 128 KiB pwrite calls, one fsync, then close + unmount. Each trial starts from the same synthetic native fixture, separate clone. Five alternating pairs, not five parallel writers. Times in ms, readback outside timers. The two filesystems do not claim identical durability.

|Pair|Driver|Accept|fsync|drain|total|
|---:|:---|---:|---:|---:|---:|
|1|ntfs3|44.247|57.539|34.457|136.243|
|1|RoadNTFS|51.309|431.617|319.917|802.843|
|2|RoadNTFS|52.213|377.513|342.592|772.317|
|2|ntfs3|41.998|37.632|22.118|101.747|
|3|ntfs3|49.507|58.410|22.575|130.491|
|3|RoadNTFS|45.893|348.218|358.734|752.845|
|4|RoadNTFS|40.080|310.915|263.904|614.900|
|4|ntfs3|34.502|42.307|16.329|93.137|
|5|ntfs3|33.742|38.739|13.338|85.818|
|5|RoadNTFS|43.883|321.041|288.328|653.252|

Median paired elapsed RoadNTFS / ntfs3 ratios: accept 1.16×, fsync 7.50×, drain 15.89×, total 6.60×. Do not extrapolate TCG numbers to a physical NVMe.

QEMU 10.0.13; guest Linux 7.3.8-arch1-1 (image SHA256 bd29bdc2a71924ae76a60fc7fc5eb1794fb224e6dd8c70bc0b0811c351a79f7c). Module built with Arch rustc 1.100.1, Debian GCC 14.2; its SHA256 is 6b1b28d1a6024be3bb4001f47b7612f4d672f61e2aa75f185f5d8b5b27bc1c29. Guest image differs from host, Kbuild reported this kernel was originally built using GCC 16.2.1.

The ACK-cut followed by a fresh guest boot passed. The independent oracle required original HOME at the cut, full exact ACTIVE selector/description/payload including all target addresses and CRCs, then new HOME plus CLEAN generation four after replay; stock kernel ntfs3 and ntfscat both read exact bytes.

Mode `media` additionally damages exactly one byte of **copies** of the acknowledged image. Payload or descriptor damage produced EUCLEAN (117) before HOME and no bytes changed. Damage to the only latest ACTIVE selector caused the old CLEAN to be chosen, confirmed by unchanged old HOME. This intentionally failing persistence property is **outside** the original power-cut-only contract. A generation with independent redundant copies needs separate proof before extending the fault model. There is no claim of general media-fault or Windows qualification.

### Source-only full parser suite
`python3 scripts/arena-parser-gate.py` creates a separate scratch image set instead of requiring a historical disk image on GitHub. Requires a C compiler, libntfs-3g development headers/library, guest NTFS3/QEMU described above, and Rust (`RNTFS_PARSER_RUSTC` optional). It uses mkntfs/ntfscp plus the native library on a regular file, verifies every sparse run and all 4 MiB of logical data using independent ntfsinfo/ntfscat. The recreated fixture is not the historical fixed-SHA image. Legacy `test-vm.sh` still checks its original fixture hash unchanged.

Fresh execution of this source-only gate: **165 passed, 0 failed, 2 intentionally ignored**. Native sparse mapping contained four allocated clusters alternating with four 255-cluster holes; all logical data independently matched.
