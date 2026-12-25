# Read-only NTFS extended attributes (EA)

NTFS `$EA_INFORMATION` (0xd0) and `$EA` (0xe0) are now exposed through the
explicit read-only Linux `user.ntfs.ea.<hex>` namespace. The suffix is
canonical lowercase hex of the exact **raw byte name**, not UTF-8 conversion,
case folding, a path or a native Linux xattr alias. For example, NTFS EA
`user.alpha` becomes `user.ntfs.ea.757365722e616c706861`. Exact raw names
`user.Case` and `user.case` coexist (verified on stock ntfs3), empty values
are valid, and a raw non-UTF8 Windows name also works. Duplicate exact names,
malformed names (empty/NUL), bad flags or bounds fail closed.

This is strictly informational support on immutable RO regular files and
ordinary directories. `listxattr` combines existing named DATA (`user.ntfs.stream.*`)
with projected EAs, using a complete length/validation pass before emitting
names. `getxattr` has exact Linux size-query, `ERANGE`, `ENODATA` semantics.
No EA set/remove, Linux ordinary `user.foo` alias, POSIX ACL, WSL UID/GID/mode
interpretation or security enforcement is added. NTFS names starting `$`
(including `$LXUID`, `$LXGID`, `$LXMOD`) or ASCII-case-insensitive `security.`,
`system.`, `trusted.` prefixes are **not projected at all**, even on direct
hex lookup. This avoids re-exporting privileged metadata through user xattrs.
Names beyond the Linux 255-byte hex-projection limit are skipped; malformed
raw entries are still validated, even if not visible.

## Checked format and bounds

The exact resident, unnamed, unflagged 8-byte EA_INFORMATION describes packed
length, count of `NEED_EA` (0x80) entries and unpacked length. The actual stock
ntfs3 format has nonzero 4-byte-aligned entry offsets including the final
entry, a one-byte flags field, one-byte raw name length, little-endian 16-bit
value length, raw name, NUL terminator, value, alignment padding. Packed
length is `sum(5 + name_len + value_len)`, unpacked exactly full `$EA` length.
A zero next offset is accepted only if it denotes the exact complete final
aligned record, never to hide trailing entries. Unknown flags, incomplete
name/value, invalid offsets, duplicate exact names, wrong packed/unpacked or
NEED_EA count, or missing EA_INFORMATION/EA pair are refused. Padding is
never returned as the user value. The entire chain is checked before list
or get, including hidden and long names, with 64 KiB raw/list cap, 1024-entry
cap and bounded exact duplicate scan. The exposed name must fit 255 bytes.

Resident EA and complete plain initialized nonresident EA streams are
supported, with checked mapping pairs, exact allocated/logical/initialized
size, disk bounds and no sparse/overlapping ranges. The common resident/no-EA
path needs only two ordinary record scratch buffers; heap value workspace is
allocated on demand for nonresident reads. EA data are never cached on a
mutable mount. Attribute lists are bounded and exact: every referenced
extension's base/sequence identity and EA list relationship is checked;
EA_INFORMATION and EA may be in distinct extension FILE records. Plain
nonresident EA can also span multiple listed VCN extents, within the existing
bounded run storage: exact VCN continuity, per-extent highest VCN, first size
fields, physical nonoverlap and complete allocated coverage are required. No
system metadata
record or symlink projection. Unsupported layouts fail explicitly, not
partial value reconstruction.

## Verified fixtures

`make ea-test` (`RNTFS_CPUSET=4-5 python scripts/ea-test.py`) generates native
32 MiB NTFS images in temporary directories, using stock Linux ntfs3 to set
resident `user.alpha`, empty `user.empty`, 4200-byte nonresident `user.blob`,
case-distinct EAs, hidden `trusted.hidden`, overlong EA name, native directory
EA and its WSL attributes. Native `ntfscp -N` prepares ordinary alternate DATA
streams on the same file, including an actual 11-stream attribute-list file.
Native stock xattr calls and independent raw EA oracle verify exact bytes,
packed lengths, offsets, flags, and names. Rust checks size querying, short
buffer ERANGE, missing/invalid query, hidden metadata, exact list membership,
ordinary unnamed bytes, independent ADS value and no mutation. Mutable mount
list/get is refused and complete image hash unchanged.

Independently constructed format-correct ATTR_LIST images put EA_INFORMATION
and EA in distinct extension FILEs (resident case records 29/30, nonresident
31/32), update only existing free MFT bitmap bits, preserve the native EA
payload and ordinary data. Stock `ntfsfix -n` and stock ntfs3 xattr read both
succeed before Rust comparison. All four malformed list reference fixtures
(wrong sequence, omitted info, duplicate entry, bad VCN) fail list and get;
8 malformed resident/nonresident images (packed length, duplicate, zero
nonfinal offset, flags, missing info, short init, allocation mismatch, sparse
flag) also refuse with SHA-256 unchanged. A synthetic valid Windows-style
raw EA name `WIN\xff`, NEED_EA flag and empty value are read exactly. Native
stock fixture/reference data and all original images remain unchanged.

Four host regression tests include exact hidden/visible semantics,
malformed chain/short-output/no-copy cases and 10,000 random buffers plus
entry-count limit, and split runlist gaps/aliases/size errors. Real kernel module compiles without unresolved panic,
unwrap or bounds symbols. No host module load, real drive, user data or
system configuration changes are involved.

## Split nonresident EA continuation

`make ea-split-test` independently relocates the second physical cluster of a
native 4456-byte `$EA` stream and creates distinct extension FILE records for
EA_INFORMATION, EA VCN0 and EA VCN1. Its stock-created first extent begins at
LCN1129, the relocated tail at LCN2500 (original LCN1130). The complete native
EA chain crosses the fragmented extent boundary; original volume cluster
count and normal unnamed data are preserved. Independent runlist+raw byte
oracle, stock `ntfsfix -n`, native stock ntfs3 `getxattr/listxattr`, Rust
projected read and ADS checks all pass, original fixture SHA unchanged.
Six further malformed split variants (VCN gap, missing continuation, physical
alias, bad highest VCN, allocation-size mismatch, short initialized size)
refuse both list and get without modifying images.

The full original native EA suite, named DATA and listed named DATA regression
suites, and baseline RO native + 80 passed/2 ignored host tests also pass with
split support. Kernel build has no unresolved panic/bounds symbols.
