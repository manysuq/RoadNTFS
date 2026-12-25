# Read-only embedded WOF system compression

This is ordinary embedded Windows Overlay Filter file-provider support in the
experimental Rust NTFS kernel module. It is not a full NTFS or Windows WOF
implementation, not a writable WOF driver, and never opens an external WIM
resource, interprets a reparse path/device, or executes compressed content.

## Supported file format

- Reparse tag `0x80000017`, WOF version 1/provider 2, file-provider current
  version 1, legacy 16-byte and current 20-byte payloads, reserved flags zero.
- All four standard file-provider algorithms: XPRESS Huffman 4/8/16 KiB
  (algorithms 0/2/3) and LZX 32 KiB (algorithm 1). LZX supports verbatim,
  aligned-offset, internally uncompressed blocks, multi-block transitions,
  repeated offsets and the fixed WIM E8 transform.
- Ordinary sparse unnamed DATA, with zero physical compressed allocation,
  exact logical/initialized/allocated bounds; authoritative
  `WofCompressedData` named stream can be resident or ordinary nonresident.
  Raw chunks, compressed chunks and exact final partial chunks are supported.
- Resident/nonresident ATTR_LIST with data extents in validated extension
  records, including resident/nonresident packed backing wholly moved to an
  extension, split packed and split unnamed sparse data, and the single
  resident WOF reparse tag in an extension. Base SI, FILE_NAME identity and
  unnamed sparse VCN0 header must remain in the base FILE. Every visited
  actual non-list attribute has a unique exact list row, with checked
  record/sequence/base references, ID/name/VCN, extent continuity, size and
  allocation. The base reparse flag and any explicit duplicate FILE_NAME
  tag must agree. Stale I30/FN duplicate flags are tolerated only with a
  validated actual WOF tag.
- Clearly unrelated alternate DATA streams can coexist and are validated
  structurally if listed. Their payloads are not read and not projected as
  xattrs on WOF inodes. The packed backing likewise has no second ADS alias.
  A noncanonical possible case-alias of the backing name is refused; for
  non-ASCII same-length potential aliases the policy is conservative.
- The ordinary file is regular, not a symlink. WOF data are read-only;
  WOF inode access is refused on experimental mutable mounts.

The table contains `(chunks-1)` little-endian 32-bit offsets, or 64-bit at
logical sizes >=4 GiB, relative to the table end. First offset is zero;
last end is exact packed stream size minus table size. The complete bounded
table is validated before inode publication (maximum 1,048,576 chunks).
Each chunk has positive length <= exact required output; equal length means
raw stored data. Packed extents are checked against physical overlap and
exact allocation; unrelated streams are excluded. List size is bounded by
MAX_RECORD (4096) and at most 128 entries. Existing dynamic mapping storage
supports up to 4096 runs with its per-mount 32 MiB large-map budget.

## Decoder and read path

Both decoders are original no_std Rust implementations, not wrappers around
a third-party kernel decompression library. Canonical codebooks validate
oversubscription/completeness (LZX permits empty unused trees), length
differentials/RLE, exact backreference history, overlap, output sizes,
input word/byte framing and raw alignment. Match copies use bounded doubling
of already initialized history; offset-one uses fill. Fast canonical prefix
tables (XPRESS 9 bits, LZX bounded main/length/pre/aligned tables) fall back
to checked canonical lookup. LZX reusable bit reservoir tracks actual
consumed position for transitions into raw blocks. Missing/invalid symbols,
runs, length, offset or compressed bytes return errors; never publish
partially decoded data.

Heap decoder state is codec-specific, zero-initialized, integer-only, and
exclusive under the inode compression mutex. Compile-time size checks and
C allocation caps enforce <=4096 bytes per codec; optional offset-page
cache <=8192 bytes. The paired packed/output scratch buffers are bounded
to one compression unit each (4–32 KiB); allocation is lazy on actual read
rather than stat/lookup, and release occurs on the last WOF file reference
or final inode eviction. A mapping retains its file reference after closing
the original FD. The mount tracks cache bytes and asserts zero at teardown.
Optional offset-cache allocation failure falls back to validated reads;
mandatory-buffer allocation failure returns ENOMEM without partial state.

The page-cache folio size matches one WOF unit when supported by the kernel
(4/8/16/32 KiB on the tested 4 KiB x86-64 kernel). A whole unit is decoded
into the inode-owned cache and copied into the locked folio exactly once;
the final partial unit has a zero EOF tail. A failed decode invalidates
the cached unit and never marks the folio uptodate. Unit-sized folios do
not combine errors from separate compressed chunks. The packed source
read path batches only mapped physical subranges in the block cache, and
logical readahead translates to its checked table boundaries and bounded
packed spans (256 KiB logical, 320 KiB packed maximum). Direct ordinary
file BIOS are never used to treat packed bytes as uncompressed data.

Kernel object inspection found no undefined panic, unwrap or bounds
symbols. On the tested build, moving XPRESS tables from stack reduced the
decode entry frame from 3608 to 88 bytes (build frame 40 bytes, plus saved
registers); LZX also uses bounded heap state rather than a multi-KiB stack
codebook. No change to existing LZNT1 codec allocation policy.

## Reproduction and test provenance

Use only private disposable regular image fixtures and the existing QEMU
harness. No host loads/mounts, physical block devices, real Data partition,
sudo, system installation, or external WIM files.

```sh
export RNTFS_CPUSET=4-5
make -j2
make wof-test
make wof-lzx-test WIMLIB=/trusted/local/path/libwim.so.15
make wof-xpress-oracle-test WIMLIB=/trusted/local/path/libwim.so.15
make wof-listed-test
make wof-geometry-test
make wof-extra-ads-test
make wof-frag-many-test
python3 scripts/run.py test
make wof-bench WIMLIB=/trusted/local/path/libwim.so.15
make wof-bench-varied WIMLIB=/trusted/local/path/libwim.so.15
```

wimlib is only an independent host fixture encoder/decoder oracle, not
linked into the module. For these tests, official Arch wimlib 1.14.5-5 was
downloaded and extracted in the project temp folder without installing it.
SHA256 `ce427ff1c914a25b985c4b76da3f2701dfd0a774c1ac6c4c8bbe9f59c5d4da47`
matched the local package index; gpgv verified the official package
signature (Lukas Fleischer, key fingerprint
`2E36D8620221482FC45CB7F2A91764759326B440`). No external library/source
archive is committed.

Format references, with no copied decoder implementation: [Microsoft
FILE_PROVIDER_EXTERNAL_INFO_V0](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_file_provider_external_info_v0),
[FILE_PROVIDER_EXTERNAL_INFO_V1](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_file_provider_external_info_v1),
[MS-XCA decoding](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-xca/26db8e62-bbd8-472c-a09e-623f6de10f0b),
[MS-XCA encoding](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-xca/c7ec7ba9-ca8f-448f-bb85-027c1516db1c),
[GPL ntfs-3g-system-compression](https://github.com/ebiggers/ntfs-3g-system-compression/blob/master/src/system_compression.c),
[GPL Linux ntfs3 XPRESS](https://github.com/torvalds/linux/blob/master/fs/ntfs3/lib/xpress_decompress.c),
[GPL Linux ntfs3 LZX](https://github.com/torvalds/linux/blob/master/fs/ntfs3/lib/lzx_decompress.c)
and [LGPL wimlib WIM LZX](https://github.com/ebiggers/wimlib/blob/master/src/lzx_decompress.c)
by Eric Biggers.

## Verified ordinary synthetic read matrix

All native comparisons use stock Linux ntfs3 in the same isolated QEMU
guest as Rust. Native libntfs fixture creation sets the actual reparse
index; packed-stream bytes checked by native ntfscat or independent raw
mapping oracle; native ntfsfix -n performed read-only. Original image
hashes checked before/after. Tests include exact full mmap data, cross-unit
and random preads, partial EOF, regular-file metadata and no packed ADS
projection. The Rust suite additionally proves actual mincore residency
of 1/2/4/8 pages after one random-byte read, concurrent 4-thread pread,
mmap after closing FD, repeated independent open/close and cache drop,
and unaffected neighbor chunks after malformed-body EIO.

| Suite | Verified cases |
|---|---|
| XPRESS manual/native | 6 valid files incl all chunk sizes, resident, raw-only, fragmented; 14 malformed metadata and 3 malformed bodies; mutable WOF refusal |
| XPRESS adaptive | 576 wimlib differential compressed blocks across 3 sizes/4 compression levels/multiple content classes; 3 native image fixtures with true adaptive Huffman and compressed final 777-byte tail |
| LZX | 358 independent differential cases (352 wimlib compressed inputs, 4 internal raw, 2 manually encoded raw/aligned and verbatim/raw transition chunks); 6 native image fixtures incl resident, fragmented, E8, transitions, compressed final partial; 4 malformed body cases |
| ATTR_LIST | 6 valid files incl resident/nonresident list, split or moved packed stream, sparse unnamed split and extension-only reparse; 14 malformed/unsupported rows/layouts |
| Geometry / V0 | 5 valid images incl 512/1024/8192/16384-byte clusters and 16-byte V0 file-provider payload |
| Extra ADS | 3 valid images incl unrelated resident/nonresident data and an unrelated stream in extension; 3 ambiguous backing-name cases refused |
| Many-run | 2 valid 4MiB+123 files with 97 packed runs (96 relocated clusters), including split listed backing; exact stock/Rust full bytes; Rust physical st_blocks=2328 (stock reports 0 in these fixtures) |

Both highly fragmented images have an exact independent raw packed-stream
oracle. Native libntfs ntfscat returned EIO after 0/exact 196608 packed bytes
respectively on these unusual layouts; actual stock native kernel ntfs3 and
Rust both read the complete ordinary file byte-for-byte. This is a utility
limitation observed on these fixtures, not a claim about all ntfs-3g reads.

One stock native listed fixture guest stalled during concurrent reader
launches before the Rust module was loaded; the test reached its 240 s
timeout. The comparison now uses native sequential byte oracle and Rust
concurrent read verification, both pass. No general native concurrency
defect is inferred from this single synthetic guest result.

Historical `wof-large-test` at commits 5610134/b7f9f88 proved actual
64-bit table offsets on one 128 MiB regular synthetic NTFS image with
4 GiB + 123 logical file, 71,041,147 packed bytes and 2 MiB table, stock
and Rust cross-4GiB preads/mmap/EOF and original hashes unchanged. The
later whole-unit/offset-cache path was intentionally **not rerun against
that logical-size scenario**: automated review rejected the combined
large test command, and the project owner explicitly limited subsequent
tests to ordinary smaller files. The historical verified result does not
constitute final-revision >4GiB native revalidation. Do not retry that
denied scenario as part of this final run.

## Measured performance (not a general filesystem speed claim)

Latest measured revision is b40f7a8 (integrated as 2383091). The subsequent
small audit guard and additional fixture commit do not alter the ordinary
nonlisted read path. Host Arch Linux / kernel 7.3.8-arch1-1, i5-12400F,
QEMU TCG 2 vCPU/768 MiB pinned to cores 4-5. Identical regular read-only
images per guest, cache=none host drive setting, same full-file content
verification, 3 rounds alternating native/Rust order; guest drops caches
before each cold workload, warm sequential is page-cache speed only.
The numbers are medians, both native and Rust MiB/s (ratio Rust/native).

First mixed simple corpus: 32 MiB logical per codec, alternating repeated
patterns and raw chunks; packed roughly 9–12 MiB.

| Codec | Cold sequential native / Rust | Cold mmap native / Rust | Cold random 4K native / Rust | Warm sequential native / Rust |
|---|---:|---:|---:|---:|
| XPRESS4K | 46.23 / 68.90 (1.49x) | 39.78 / 69.06 (1.74x) | 19.36 / 24.85 (1.28x) | 3035 / 3101 |
| XPRESS8K | 59.43 / 112.65 (1.90x) | 53.58 / 115.59 (2.16x) | 21.14 / 28.86 (1.37x) | 2996 / 3208 |
| XPRESS16K | 70.63 / 186.86 (2.65x) | 66.68 / 188.36 (2.83x) | 19.85 / 37.62 (1.90x) | 2943 / 3590 |
| LZX32K | 64.83 / 95.15 (1.47x) | 67.29 / 98.33 (1.46x) | 15.98 / 21.79 (1.36x) | 3026 / 3476 |

Independent varied entropy corpus: 32 MiB per codec, signed wimlib adaptive
encoding (level 20), 25% raw chunks, variable repeated/half-random/random,
low entropy, structured and E8 pattern bytes; packed 14.48–15.75 MB
decimal. Every expected byte is generated independently of the decoder.

| Codec | Cold sequential native / Rust | Cold mmap native / Rust | Cold random 4K native / Rust | Warm sequential native / Rust |
|---|---:|---:|---:|---:|
| XPRESS4K | 32.29 / 41.86 (1.30x) | 27.42 / 41.59 (1.52x) | 15.37 / 20.13 (1.31x) | 3046 / 3123 |
| XPRESS8K | 36.08 / 56.26 (1.56x) | 34.00 / 56.92 (1.67x) | 13.86 / 19.75 (1.43x) | 2847 / 3329 |
| XPRESS16K | 42.61 / 79.58 (1.87x) | 41.13 / 81.14 (1.97x) | 12.30 / 20.77 (1.69x) | 3024 / 3518 |
| LZX32K | 42.48 / 64.14 (1.51x) | 46.42 / 63.49 (1.37x) | 10.75 / 15.64 (1.45x) | 2989 / 3564 |

All 24 cold median comparisons and all 8 warm medians in these specific
two synthetic corpora are faster. This does not establish faster general
NTFS, write throughput, actual Windows performance, hardware NVMe
throughput, arbitrary corpus or every individual run. Baseline LZX was
42.97 MiB/s cold seq / 8.33 MiB/s random vs native 66.30 / 15.22; the
main improvements were matched compression-unit page-cache folios,
batched packed-source reads, bounded readahead, and codec workspace/bit
reader optimization. Both raw benchmark logs preserve every sample.

## Remaining limits

No WIM-provider external file access, no unknown provider/algorithm,
encrypted backing, noncanonical possible packed-name aliases, nested lists
or extension-only SI/FN/unnamed DATA VCN0. Unrelated ADS on WOF inodes are
not projected; no WOF writes, transparent uncompression on writes,
allocation changes or Windows recovery guarantees. No real Windows system
volume or chkdsk was used. Unit-sized minimum folios rely on kernel support
and may return ENOMEM under severe high-order memory pressure rather than
silently switching to an incompatible mapping. All validation above is on
small private synthetic ordinary images except the explicitly historical
64-bit table test; no user data, host block device or host module touched.


Final integrated source at 51fca7f (before this documentation commit)
passed all seven ordinary WOF suites above, 89 host tests passed / 2
ignored, native ordinary RO, LZNT1 compression, named/listed ADS and
ordinary attribute-list regressions. Build and undefined-symbol audit
pass. The final checkout retains the complete native/host suite logs as
ignored build evidence in `tmp/final-verified-*.log`; every benchmark
sample from the measured lazy-cache revision is retained in
`tmp/final-benchmark-simple-samples.log` and
`tmp/final-benchmark-varied-samples.log`. The synthetic temporary images
are removed by their test harnesses; no user data are included.
