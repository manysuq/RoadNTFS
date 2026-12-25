# Read-only WOF file-provider system compression (XPRESS and LZX)

WOF here means ordinary embedded file-provider data only: reparse tag
0x80000017, WOF version 1/provider 2, file-provider version 1 and reserved
flags zero; 4 KiB, 8 KiB and 16 KiB XPRESS Huffman chunks plus 32 KiB LZX. This does **not**
open an external WIM file, interpret an arbitrary reparse path/device,
execute anything or make a symlink. Provider WIM, unknown versions/flags,
unknown codecs are refused in this version. No writes or automatic
conversion/uncompression on writes are supported. WOF inodes are refused
on mutable experimental mounts.

## Checked regular-file format

The unnamed DATA stream must be entirely sparse, with zero physical compressed
allocation and valid logical/initialized/allocated bounds. The single named
`WofCompressedData` stream is the actual backing data, either resident or
plain nonresident, with exact initialized/logical size, allocation coverage,
checked nonoverlapping physical runs. A bounded ATTR_LIST subset is described below.
Actual SI reparse flag/tag and base FILE identity/name are validated; native
FILE_NAME/I30 duplicate flags may be stale (observed on the libntfs-created
stock-readable fixture), but an explicitly stored different reparse tag is
refused. WOF is presented as a regular file, not relative symlink; direct
named compressed-stream xattr alias is not exposed.

The chunk table has `(chunks-1)` little-endian 32-bit offsets, or 64-bit at
uncompressed sizes >=4 GiB, relative to the end of the table. First chunk
start is zero and last end is exactly named stream logical size minus table
length. Entire offset table is checked before inode publication, bounded to
1 Mi chunks and read in ordinary 4 KiB scratch increments. Every chunk's
compressed size is positive and no larger than the exact expected
uncompressed chunk size; equal size means raw stored chunk, shorter size
uses checked XPRESS or LZX decode. Last partial chunk is bounded by exact file size.
Offsets and compressed source reads are checked again at read. Resident
compressed data are retained in the already-owned inode resident buffer;
nonresident reads use existing run storage and per-inode compressed unit
cache. Cache is invalidated before a decode, and the completed unit is only
published on success; stale bytes are never served after a failed decode.

XPRESS Huffman decoder is independently implemented in no_std Rust from
MS-XCA, with a bounded complete canonical codebook, little-endian word
lookahead, checked interspersed extended lengths, and overlapping LZ77 copy.
No external decoder or kernel module dependency, heap allocation or
unbounded stack arrays. Unresolved kernel panic/unwrap/bounds symbols are
absent in the module build. Existing LZNT1 path remains separate.

Format references (no copied implementation): [Microsoft FILE_PROVIDER_EXTERNAL_INFO_V1](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_file_provider_external_info_v1),
[Microsoft MS-XCA decompression](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-xca/26db8e62-bbd8-472c-a09e-623f6de10f0b),
[Microsoft MS-XCA encoding](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-xca/c7ec7ba9-ca8f-448f-bb85-027c1516db1c),
[GPL ntfs-3g-system-compression (Eric Biggers)](https://github.com/ebiggers/ntfs-3g-system-compression/blob/master/src/system_compression.c),
[GPL Linux ntfs3 XPRESS codec (Eric Biggers)](https://github.com/torvalds/linux/blob/master/fs/ntfs3/lib/xpress_decompress.c).

## Native validation

`make wof-test` (`RNTFS_CPUSET=4-5 python scripts/wof-test.py`) independently
constructs ordinary regular NTFS image fixtures, converts their unnamed data
stream to format-correct sparse DATA and adjusts native allocation bitmap,
creates named packed stream via native `ntfscp` and WOF reparse/index via
libntfs-3g. It uses independent canonical XPRESS encoding of literal/match
chunks (including multiple distances, variable token lengths, byte/u16
extended lengths and word-boundary lookahead), interleaved with raw chunks.
Stock ntfsfix -n and named packed bytes checked read-only; stock Linux ntfs3
and Rust driver in isolated QEMU read all six fixtures (XPRESS4K/8K/16K,
resident backing, raw single chunk, fragmented packed backing with physical
tail relocated). Full ordinary file mmap bytes, cross-chunk and 37 random
preads/file, EOF partial read, regular-not-symlink and no packed ADS alias
are exact, all images unchanged. 14 malformed metadata fixtures refuse
inode publication (provider/version/flags, offset table, sparse source,
physical alias, wrong filename tag/SI flag, short init, missing packed stream),
three corrupted compressed body fixtures return EIO, unaffected raw chunks
remain readable and no stale cached content is returned; mutable WOF access
refuses without writing image. Host XPRESS regression tests exercise all
three chunk sizes, offset-two overlap, truncated/oversubscribed/invalid
backreference/oversized match and 10,000 random buffers. Only synthetic
regular files and QEMU guest block images are touched.

`make wof-large-test` checks actual 64-bit offset tables in a 128 MiB regular
image with logical size 4 GiB + 123, 71,041,147 packed bytes and a 2 MiB
offset table. Native ntfs3 and Rust x86-64 kernel read exact high offsets,
cross the 4 GiB boundary, mmap near 4 GiB and read the final partial chunk;
original image hashes unchanged.


## LZX (32 KiB, file-provider algorithm 1)

The independent no_std Rust decoder handles verbatim, aligned-offset and
internally uncompressed LZX blocks in an independent WIM-format chunk.
Canonical codebooks use checked differential lengths, bounded RLE,
complete nonempty codes, explicit empty unused codes, validated repeated
and explicit match distances, exact block lengths, checked overlapping
copy and fixed-size E8 postprocessing. Raw, odd-length padding and word
alignment are checked before access. Mutable WOF policy remains unchanged.
The per-inode integer-only codebook workspace is zero-initialized by C,
size queried through the FFI and bounded to 4096 bytes; it is reused
exclusively under the compression mutex and freed with the inode. Kernel
objdump shows the LZX decode entry frame is 136 bytes (plus saved registers),
not the 2792-byte stack implementation initially tested. The linked parser
object has no undefined panic/bounds/unwrap symbols.

Format references: GPL Linux ntfs3 LZX implementation by Eric Biggers
([lzx_decompress.c](https://github.com/torvalds/linux/blob/master/fs/ntfs3/lib/lzx_decompress.c))
and LGPL wimlib WIM LZX format reference
([lzx_decompress.c](https://github.com/ebiggers/wimlib/blob/master/src/lzx_decompress.c)).
The Rust parser is an independent implementation, not a C-library wrapper.

Run `make wof-lzx-test WIMLIB=/trusted/local/path/libwim.so.15`. The external
wimlib is only an independent *host fixture encoder/oracle*, never linked into
the kernel module. In this Arch test the official 1.14.5-5 package was
downloaded and extracted in the project temp folder without installation;
SHA256 ce427ff1c914a25b985c4b76da3f2701dfd0a774c1ac6c4c8bbe9f59c5d4da47
matched the local package index and gpgv verified the official package
signature. Neither library nor downloaded sources are committed.

352 independent wimlib-compressed inputs over four compression levels,
multiple sizes up to 32768 and ten content classes, plus four manually
encoded internal raw blocks and one manually encoded multi-block
raw/aligned-offset compressed chunk, are cross-checked against wimlib's
decoder and Rust byte-for-byte (357 cases). Native QEMU ntfs3 and Rust
mount actual synthetic regular NTFS images with the compressed chunks:
mixed compressed/raw + E8 translation, resident backing, fragmented
backing, internal raw + aligned match block, and compressed final partial
chunk. Exact mmap, random preads, cross-chunk and EOF checks. Four malformed
block headers return EIO without stale-cache publication and independent
raw chunks remain readable. Original image hashes unchanged. Two focused
host tests cover raw alignment/padding truncation, invalid repeat offsets,
canonical table over/under-subscription, empty tree refusal and 10,000
random malformed buffers.

## Listed WOF data extents

Supported base-record identity subset: actual SI, all FILE_NAME links,
resident WOF reparse point and unnamed sparse DATA VCN0 remain in the base
FILE. The ATTR_LIST itself may be resident or ordinary nonresident (bounded
to a record-sized list). The named WofCompressedData stream may be resident
or nonresident in a DATA-only extension record, split across multiple
nonresident extent records; the sparse unnamed DATA may also be split
into extension extents. Every referenced record has exact base reference
and sequence; every actual non-list attribute in each traversed record
must have its exact unique list entry. List rows are individually resolved
by ID/name/VCN, nested lists, hidden attributes, unrelated named streams,
extension identity metadata and extension reparse points are explicitly
refused in this subset. Packed mapping uses the existing checked dynamic
run storage and requires exact VCN continuity, allocation and initialized
size; unnamed extents must be entirely sparse and cover the base allocated
size exactly. Full WOF offset-table validation remains before inode
publication. Ordinary listed-file readers explicitly refuse an
extension-only reparse entry rather than serving ordinary sparse zeros.
No writer behavior is added.

`make wof-listed-test`: stock ntfsfix -n and named packed-stream ntfscat
verify 5 synthetic listed images. Stock native ntfs3 and Rust QEMU check
all five full-file mmap and read results, resident/nonresident list,
resident/nonresident backing moved wholly to extension, split packed
backing and split unnamed sparse data. Eleven malformed/unsupported
fixtures reject inode publication (bad sequence, name, VCN, omitted
base/extension, physical overlap, bad parent, duplicate row, hidden
extension identity, non-sparse unnamed continuation, extension-only
reparse). Original image hashes unchanged.


### Resident reparse point in an attribute-list extension

The base still owns SI, all FILE_NAME links and the unnamed sparse DATA
VCN0 header. The single resident WOF reparse point can now reside in an
exactly referenced extension record (DATA and reparse only). Lookup may
identify a candidate from the base SI reparse flag and sparse header,
including stale I30 duplicate flags, but validates the complete list,
actual WOF provider/version/tag and full backing mapping before inode
publication. Any absent, duplicate, foreign/unknown or malformed reparse
point fails closed; ordinary listed-file readers still explicitly reject
reparse list rows they cannot support. Ordinary ADS projection also
rejects these listed WOF candidates so the packed backing cannot become
a second xattr alias. Six valid native/Rust QEMU fixtures now include a
resident WOF reparse point stored in the extent with nonresident list;
14 malformed/unsupported fixtures reject provider/tag, missing point,
wrong base reference, hidden extension attributes and all previous cases.
All original hashes unchanged. Ordinary attribute-list and named-stream
regressions, host 86 passed / 2 ignored and native read-only matrix pass.
