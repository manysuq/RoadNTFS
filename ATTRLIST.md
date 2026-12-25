# Attribute list support (RO file data)

For listed files whose directory filename is still in the base record, the
reader resolves the unnamed $DATA from all listed MFT segments, including
VCN0 in an extension record. Supports resident or single-extent nonresident
$ATTRIBUTE_LIST up to 4096 bytes/128 entries, at most 32 DATA runs. The list
is parsed into bounded scratch (extra 4096 bytes in lookup work). Every
visited unnamed DATA attribute must have exactly one corresponding list
entry; each selected list entry is matched by ID, VCN, file-record reference
and generation, and an extension's base file-reference must equal the
original file record+generation. No nested list recursion. VCN continuity,
logical size, total allocated VCN span and physical overlap are checked.
Supports ordinary, sparse and LZNT1 compressed DATA; compression unit metadata
is taken from VCN0 and subsequent extents allow exponent 0 or 4.
All listed file writes deliberately refused by the existing writer proof.
Metadata/internal streams, directories with lists, attribute-list split
extents, unnamed DATA list >4096, and filename in an extension are not yet
supported.

Test: `RNTFS_CPUSET=4-5 python3 scripts/attrlist-test.py`. Stock ntfs3 first
prepares free MFT records in a disposable regular-file clone. Independent
Python on-disk fixture generator creates four format-correct cases:
split plain extents, VCN0 moved wholly outside base, nonresident list,
compressed split extent. Native ntfscat independently equals expected
255123-byte payload; real QEMU Rust/stock ntfs3 both read exact all bytes,
cross-boundary pread and mmap for all four. Incorrect MFT sequence,
noncontiguous VCN and incorrect base reference each refused by Rust.
All seven attached images read-only and SHA256 unchanged. Normal RO
regression + 18/18 unit tests incl deterministic malformed-list fuzz PASS,
no parser.o panic references. Stock ntfs3 7.3.8 expects later compressed
segment c_unit=0; reader additionally accepts 4 as written by other
NTFS implementations (see Linux ntfs3 extent-check patch discussion
https://lore-kernel.gnuweeb.org/ntfs3/20261205-b4-ntfs3-extent-checks-v2-2-dc320696db6a%40proton.me/T/).

No host mount, disk-device write, or publication.
