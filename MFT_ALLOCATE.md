# Mount-only adjacent MFT cluster allocation (kind 53)

`experimental_mft_allocate` is a distinct, explicit RW custom-journal mount
option. It cannot be combined with journal initialization or spare-only
`experimental_mft_init`. A pending transaction is recovered first, and a
recovery mount does not initiate another growth operation. It is intentionally
limited to the following subset:

- 512-byte sectors, 4 KiB clusters/index blocks, 1 KiB FILE records; ordinary
  nonlisted MFT DATA runlist (within the existing parser run-count bound),
  first run anchored at the BPB `$MFT` LCN, contiguous logical coverage and
  nonoverlapping physical extents.
- Existing MFT DATA initialized size = logical size = allocated size, and
  initialized record count divisible by four. Existing MFT bitmap covers the
  four newly added records and their bits are all clear. No bitmap enlargement.
- Exactly one physical cluster immediately following the final physical MFT extent
  is free in the volume `$Bitmap`, within volume bounds and not referenced by
  **any** active MFT attribute. Exclusive ownership of existing MFT, mirror,
  both metadata bitmaps and reserved journal is audited as in kind 36. A free
  but referenced LCN is an error, not usable free space.
- The final mapping-pair length field has sufficient width for one additional
  cluster. No new run or attribute-header relocation. Existing native writer
  record-count and metadata scan limits remain enforced.

The operation changes only the one native volume allocation bit, initializes
four canonical unused FILE records, extends the final MFT mapping-pair
length (all preceding pairs and signed LCN deltas remain byte-identical) and highest VCN, updates MFT0's allocated/logical/initialized DATA sizes,
and copies the exact new clean primary to `$MFTMirr`. The original bytes of
the free cluster are logged and can be restored. Count and immutable mapping
are refreshed exclusively in pre-root mount attach; the operation never
changes a live inode-visible Volume. Ordinary create can then use the new
FILE slots while the MFT mapping remains fixed for the mount lifetime.

## Recovery

Kind 53 uses the dedicated kind 36 primary/mirror protocol with a fourth target
(the physical native volume bitmap block). Order of targets is primary, new
MFT cluster, mirror, bitmap. The journal stores four old blocks (slots 2–5),
four new (6–9) and exact old/new-count dirty primary images (10/11), all CRC32C
protected. Old count and delta=4 are stored in the header. The generic journal
replay path refuses both special MFT kinds. No native NTFS log records are
created.

Forward durable publication: PREPARED → old-count dirty primary → reserve
native bitmap bit → initialize new FILE block → publish new clean mirror →
publish new-count dirty primary → COMMITTED → new clean primary → CLEAN. Each
step is flushed. PREPARED recovery repairs torn mirror first if needed to
preserve an exact bootstrap, then old dirty primary → old mirror → restore
original free-cluster bytes → restore old volume bitmap → old clean primary →
CLEAN. COMMITTED requires exact new bitmap, new spare and new mirror; only new
clean primary may still need publication. Because old/new bitmap differ by
one bit, any sector-subset tear produces one of these two exact images.
Unrelated bitmap damage is refused in either state, rather than overwriting
unrelated allocation bits from a recovered or forged log. The journal itself
also checks that exactly one bit changes 0→1.

All logged new and intermediate bytes are independently reconstructed from
checked old geometry and old overlay; both old/new candidate MFT maps are
limited to the same exact contiguous prefix. The logged physical plan is
recomputed from BPB, MFT allocation and independent `$Bitmap` mapping. A
malformed target/checksum or nonexclusive free cluster cannot drive writes.
Explicit journal recovery alone may provisionally bootstrap from BPB MFTMirr
if primary MFT0 is torn; exact mirror history, count and old ownership checks
must all succeed. Ordinary RO never uses mirror fallback. Post-recovery,
ordinary clean volume and metadata audit run before exposing root.

## Current validation

The host simulator covers before/after/torn failure injection at positions
1–34 of the forward publication/write/flush sequence (102 combinations), and 864 repeated recovery
cuts from pending torn histories. A separate refusal test proves a forged
multi-bit journal transition or unrelated bitmap damage causes zero writes.
The existing kind36 suite remains exercised by the same generic protocol
implementation. A real synthetic native NTFS volume grows 76→80 then 80→84
records, each step consuming exactly one volume cluster and adding four free
MFT entries. Ordinary journal remount and stock Linux ntfs3 remount read
existing data exactly. `ntfsfix -n` independently reported successful MFT and
MFTMirr processing and alternate boot sector check on the 76→80 image; SHA-256
unchanged before/after that read-only validation. The native write-cut matrix
observed 13 forward write ordinals and 6/6/7/6/2 recovery write ordinals on
bitmap/spare/mirror/primary/committed-primary histories, each verified against
the complete original or committed image outside the journal. In a separate
final-binary native directory fixture, Rust allocated inode 76 in the same
76→80 growth mount, wrote and fsynced a marker; stock ntfs3 read it after
unmount. No real device or host kernel module load is used.

Run `RNTFS_CPUSET=4-5 python scripts/mft-allocate-test.py` for independent raw
BPB/mapping-pair/bitmap and whole-image oracle, actual native write-cut
sweep, engineered sector tears and repeated interrupted recovery, refusal
matrix, Rust same-mount allocation from new FILEs and native data remount.
The older `scripts/mft-init-test.py` still tests spare-only kind36. All
images are disposable ordinary files in isolated QEMU guests.

No new MFT run, arbitrary relocation/fragmented allocation strategy, MFT bitmap
expansion, online MFT growth or native Windows crash interoperability is
claimed. Native NTFS journal replay is not implemented. This experiment
requires a validated narrow layout and functioning block write/flush ordering;
all unsupported layouts fail closed.

## Ordinary multi-run extension

The same kind53 format and deterministic single-run reconstruction are
retained. A separate raw fixture generator relocates two final logical MFT
clusters of a native 76-record image (independently updates volume allocation
bits and mapping pairs, leaves all initialized logical FILE bytes unchanged).
It creates a two-run positive-delta layout `[(0,4,17),(17,1200,2)]`, and a
three-run negative-delta layout `[(0,4,17),(17,2500,1),(18,100,1)]` (VCN, LCN,
cluster count). Both pass stock ntfsfix -n, stock ntfs3 and ordinary Rust
journal mount before growth. Both then grow 76→80→84 with the independent
exact normalized image oracle, native stock remount and ntfsfix check after
each operation. A stock-valid third fixture makes the last run's adjacent
physical cluster an earlier MFT extent; allocation refuses byte-identically.
Free but referenced and occupied-adjacent candidate fixtures likewise refuse.

Cross-version recovery was tested with copies of actual PREPARED and COMMITTED
single-run logs generated by the previous 6484201 module, not regenerated by
the updated mapping code. Both recovered with the multi-run implementation to
exact old/new image respectively, stock ntfs3 remount, unchanged originals.
There is no need to change journal kind or log version. Host regression adds
single-run byte-identical mapping reconstruction, negative signed-delta last
pair, length-width overflow and malformed pairs, and old/new candidate
geometry tests rejecting new separate tail run, physical alias and logical gap.
Run `RNTFS_CPUSET=4-5 python scripts/mft-allocate-multirun-test.py` for the
native fixture suite. Optional `--legacy-dir tmp/compat53` uses previously
captured private single-run fixtures (not committed). The negative-delta
fixture also exercises the existing actual-write-cut/repeated recovery matrix
and same-mount Rust new FILE allocation with a relocated journal anchor.
