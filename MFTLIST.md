# Read-only split $MFT:$DATA bootstrap

Supports $MFT base record with resident or a single nonresident
$ATTRIBUTE_LIST (up to 4096 bytes/128 entries, ≤32 DATA runs). Parses bounded
headers and starts with a validated VCN0 segment at the boot MFT physical
offset. Each next MFT extension record must fit entirely inside the
already-decoded MFT prefix. Validates exact VCN continuity, record generation,
base file reference, attribute ID, run bounds, non-sparse/non-compressed
mapping, no physical overlap, final allocation size and initialized record
count. Refuses unreachable/circular/out-of-order extent bootstraps rather
than guessing where records live. Explicitly refuses any experimental RW
mount for a listed MFT; the ordinary overwrite proof also rejects it.

Test `RNTFS_CPUSET=4-5 python3 scripts/mftlist-test.py`: independently
construct two valid split MFTs from native mkntfs/ntfscp seed, one resident
and one nonresident attribute list; base and mirrored record0 updated,
record27 allocation bit set and record27 inside first 8 clusters.
The file payload in the second MFT segment is independently read by
ntfscat; real QEMU Rust/stock ntfs3 both read it byte-for-byte. Bad variants
(reference to record beyond the reachable prefix, stale extension generation)
refuse mount. Separate writable disposable VM clone proves explicit
EOPNOTSUPP on experimental RW mount. All original and test volume hashes
unchanged. 18/18 unit tests, normal RO/RW/fault, ATTR_LIST and compression
regression suites pass; parser.o has no panic references.
