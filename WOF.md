# Read-only WOF file-provider system compression (XPRESS)

WOF here means ordinary embedded file-provider data only: reparse tag
0x80000017, WOF version 1/provider 2, file-provider version 1 and reserved
flags zero; 4 KiB, 8 KiB and 16 KiB XPRESS Huffman chunks. This does **not**
open an external WIM file, interpret an arbitrary reparse path/device,
execute anything or make a symlink. Provider WIM, unknown versions/flags,
unknown codecs and LZX are refused in this version. No writes or automatic
conversion/uncompression on writes are supported. WOF inodes are refused
on mutable experimental mounts.

## Checked regular-file format

The unnamed DATA stream must be entirely sparse, with zero physical compressed
allocation and valid logical/initialized/allocated bounds. The single named
`WofCompressedData` stream is the actual backing data, either resident or
plain nonresident, with exact initialized/logical size, allocation coverage,
checked nonoverlapping physical runs. No ATTR_LIST WOF representation yet.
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
uses checked XPRESS decode. Last partial chunk is bounded by exact file size.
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
