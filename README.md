# Strict commit lower bound and conditional atomic record (pure research)

No kernel module, physical disk reads/writes, host mounts or real device
tests. Rust memory model only; no native speed measurement.

## Indistinguishability

Assume generic block storage permits separately submitted data and marker
writes to persist in arbitrary subsets/tears before a completed durability
barrier. Assume ordinary crash recovery must expose exact OLD or NEW
(unacknowledged writes may choose either), and a valid independent durable
witness naming corrupt committed DATA must refuse rather than silently
drop the acknowledged transaction. Write marker plus data before one FF:
a valid marker with missing separately persisted high-entropy postimage is
an ordinary pre-ACK cut. The identical durable bytes can result after ACK
if the postimage reverts to its old bytes; the valid witness remains.
Refusing the first violates ordinary recovery; returning OLD for the
second silently loses acknowledged DATA. Cannot reconstruct arbitrary
missing high-entropy data from a small digest. Exact 39 examples (all 7
incomplete subsets of a 3-block write and each of 32 reverted real-sized
4KiB postimages). This is an ordering/observability lower bound, NOT a
universal elapsed-time bound, and depends on the named failure contract.
If independent witness and all data really persist atomically together,
or application/driver can overlap stable edges, the assumptions differ.

Two full replicas with one final barrier recover exact NEW after any ONE
payload block error if the witness is intact, but one bad block in BOTH
copies can produce the same ordinary incomplete state; choosing OLD loses
ACK. This bounded corruption model is not equivalent to existing strict
valid-witness refusal. No single-barrier downgrade proposed.

## True power-failure atomic record (conditional)

128KiB full DATA + rich independently sealed 4KiB witness requires a
conservative 256KiB power-of-two atomic record. Two naturally aligned
preallocated banks, exact owner/sequence/logical+physical map and per-block
CRC. Write entire inactive bank record as ONE truly power-fail atomic
command, durable completion (FUA or one subsequent flush preserving atom),
then ACK; no split/retry fallback after attempted I/O. Old/new whole valid
records only for an ordinary cut. Both headers valid, adjacent gen/parity;
any corruption (including selected valid witness+wrong DATA, invalid
header or nonzero padding) fails closed; no arbitrary CRC collision claim.
Warm selected-record stability barrier before reuse even selected clean;
newly visible record after ambiguous command is not assumed durable.
Final native handoff: current complete DATA retained until HOME stable,
then alternate atomic clean publication. Whole native mapping unchanged;
no automatic raw native mount while private dirty/recovery pending.
Later native DATA after proven clean marker cannot be overwritten by a
stale bank. Direct-home 128KiB true atomic command only if exact physical
contiguity/alignment and hardware capability; explicit conditional scope,
not a software corruption witness equivalent before ordinary checkpoint.
Fragmented plans can use contiguous atomic journal record if hardware
really supports 256KiB, or fall back pre-I/O to existing safe protocol.

Pure tests cover all ordinary command outcomes, stable/volatile error,
warm guard EIO, gen overflow, malformed identity, 69 HOME/clean cuts,
stale native handoff, layout/capability flags, and explicit format resume.

## Capability observations and sources

Read-only queue sysfs on user PC 2026-12-27 07:21 +10: nvme0n1 logical and
physical 512 B, write-back, FUA=1; Linux atomic min/max/maxbytes 512 B,
boundary 0, max request 256 KiB. sda/sdb atomic limits 0 and FUA=0
(sdb physical4KiB does NOT imply atomic4KiB). No device contents opened.
Thus no 4KiB or 128/256KiB power-fail atomic capability advertised here;
this mode must refuse on current device.

Linux kernel headers 7.3.8 expose bdev_can_atomic_write,
bdev_atomic_write_unit_min/max_bytes, queue_atomic_write_max/boundary_bytes
and REQ_ATOMIC. Require exact truthful hardware limits, partition absolute
alignment, single unsplit command and DMA segment/transfer bounds.
Official Linux atomic write contract:
https://docs.kernel.org/next/filesystems/ext4/atomic_writes.html
NVMe Linux source (NAWUPF and atomic limits):
https://github.com/torvalds/linux/blob/master/drivers/nvme/host/core.c
QEMU 11.1.4 local help advertises configurable AWUPF/NAWUPF. But upstream
source nvme_atomic_write_check serializes overlapping queues, ordinary
nvme_blk_write uses dma_blk_write / blk_aio_pwritev with no atomic backing
transaction; a larger advertised value is NOT proof of actual power-fail
atomic regular-file backing. Do not configure fake units for qualification:
https://github.com/qemu/qemu/blob/master/hw/nvme/ctrl.c
https://www.qemu.org/docs/master/system/devices/nvme.html

Conditional 4KiB native MFT-page exchange is separate: exact target + pool
+ resident CRC witness record in same physical atomic page, DATA shadow
stable then whole MFT page swap+FUA, no crosslink or intermediate DATA
HOME. Current hardware lacks this 4KiB capability; no implementation on
real disk. A purported 512B single-sector runlist-only edit preserving
existing USA requires unsupported exception to documented next-update-
sequence procedure, so not asserted native-safe:
https://learn.microsoft.com/en-us/windows/win32/devnotes/multi-sector-header
