# Mount-only initialization of preallocated MFT spare records

`experimental_mft_init` is an explicit experimental journal mount option.
It requires an existing clean custom journal (not `experimental_journal_init`),
RW mount, 512-byte sectors, 4 KiB clusters/index blocks and 1 KiB FILE records.
It initializes only the remaining 1–4 FILE records in the next physical MFT
block, already owned by the MFT. Old initialized bytes of a partial block
are preserved. It changes record 0's DATA logical and initialized sizes,
not its allocated size, mapping pairs, MFT bitmap, volume bitmap, or any
ordinary file's mapping. The old writer record-count limit remains in effect.
No runtime geometry mutation is allowed: the Rust volume count is refreshed
only before the C mount exposes root/inodes. Existing pending recovery takes
priority over initialization; a recovery mount never initiates a second growth.
No spare, unsupported geometry/attributes, allocated new bitmap bits, or
conflicting ownership cause refusal without writing a fresh transaction.

## Recovery protocol (kind 36)

Primary record 0 shares a physical block with dirty record 3. Thus this
transaction cannot use the generic metadata redo/undo protocol. The exact
three block plan is `[primary, spare, mirror]`. Old and new clean images are
logged in slots 2–4 and 5–7. Slots 8/9 retain the deterministic old-count and
new-count primary images with dirty record 3; their CRC32C is stored in
header argument/write_offset. Header offset/length describe the old record
count and initialized slot delta. Every payload and target is independently
reconstructed and verified, including old-overlay allocation and ownership
proofs for MFT, $MFTMirr, both bitmaps and reserved journal. CRC is a corruption
check, not a cryptographic signature. Clean primary and mirror must initially
be identical; no arbitrary mirror-only repair is performed.

Forward durable publication order after logging all payloads:

1. PREPARED header.
2. Old-count dirty primary.
3. New spare FILE block.
4. New-count clean mirror.
5. New-count dirty primary.
6. COMMITTED header.
7. New-count clean primary.
8. CLEAN header.

Each publication is flushed. PREPARED recovery restores old data and old
count. If mirror was torn while primary is exact, restore mirror first so
there is always an exact bootstrap witness; then old dirty primary, old
mirror, old spare, old clean primary and CLEAN. COMMITTED requires the exact
new spare and new mirror (both flushed before commit); its only target repair
is new clean primary before CLEAN. Impossible histories, CRC errors, arbitrary
old/new differences, aliasing, dual bootstrap damage, or incorrect record
counts fail closed. Explicit journal recovery may provisionally parse the BPB
mirror if primary record 0 cannot be parsed; only pending kind 36 with exact
verified mirror and ownership allows that candidate to be used. Ordinary RO
never uses this fallback. All later mounts recheck clean volume and metadata
allocation before root exposure.

## Validation

`RNTFS_CPUSET=4-5 python scripts/mft-init-test.py` uses disposable regular
images in isolated QEMU guests. No real block devices, host module loads or
native disk writes are involved. It independently parses raw NTFS on the host
and verifies native Linux ntfs3 remounts in the guest. Host protocol tests
cover 84 forward cuts and 240 repeated recovery cuts, malformed logs and
impossible histories. Native suite tests full 68→72 and partial 69→72
initialization, repeated 72→76 initialization, native allocation from a
new FILE slot, exact preservation of all bytes outside the journal on every
one of 12 actual forward write powercuts, and every actual recovery write
powercut from torn spare (5), mirror (6), primary (5) and committed-primary
(2). Native statfs free MFT count rises by the initialized slot delta; free
volume clusters stay unchanged. A separate native directory fixture exercises
ordinary Rust file creation in the same growth mount (old 72/new 76); Rust
allocated inode 72, wrote and fsynced a marker; stock ntfs3 read it after
unmount. A raw oracle also verifies old stale uninitialized bytes restored
on rollback, and all input fixtures remain byte-identical.

Malformed cases include occupied spare bitmap bit, incorrect mirror bitmap,
shared mirror allocation, incorrect mirror owner, short MFT bitmap, overlap
with journal anchor, clean-state primary/mirror damage, corrupt dirty log,
forged target, CRC-recomputed forged payloads, recovery journal alias and
wrong-kind mirror bootstrap. Refusal leaves the image byte-identical.

This is not general MFT allocation, online MFT growth, native NTFS $LogFile
replay, general Windows crash interoperability, or a production driver. It
requires the proven geometry/layout subset and functioning write/flush barriers.
Unsupported layouts are intentionally refused. Native stock interoperability
is verified only on the synthetic images described above.
