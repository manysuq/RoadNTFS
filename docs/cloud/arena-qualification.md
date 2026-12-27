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
This initial gate tests a power cut on an otherwise readable device. Do not infer tolerance of a newly corrupted latest selector after its acknowledged fsync:
with one valid older clean selector and a now-checksum-invalid newly damaged active selector, that media fault can be indistinguishable from an interrupted publication.
Power-cut atomicity, deliberate media corruption, post-disconnect data retention, and Windows compatibility are distinct claims. No generic filesystem durability claim is made here.

## Transfer provenance
`source-refs.tsv` links the source tips on the original machine to this private, filtered source-only history.
Disk images (including a tracked synthetic sparse fixture), binary modules, build output directories, raw logs, and local paths were not transferred.
The original unmodified histories stay on their original computer. This repository contains committed project states, not uncommitted side experiments.
The sparse legacy fixture is not needed by this arena probe. The default `main` is the original baseline, not a merge of every experimental branch.
