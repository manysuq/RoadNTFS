# One native logical EOF adapter for S

## Functional step toward an ordinary inode path

Before this stage the newer wide, native-SI and borrowed-source chain
required page-aligned DATA lengths. The older #46 matched-EOF adapter
was a **different source build and registration format**, with a
256-page reserve limit. Keeping separate modules for ordinary file
sizes is not a suitable general kernel-driver architecture.

This isolated unified adapter builds on #53. One compiled kernel module
and one explicitly versioned registration family (`RTUXGEN1`,
`RTUXMD01/HD01/CK01`) use native logical lengths, independently
derived physical extent counts, and the same ordinary inode/parser/
native-SI builder in both geometries. Record both actual initialized
logical lengths in each mount's registration and native origin state;
compare them before exposing the writer. Actual nonresident allocated
size is checked as round-up(logical length, 4096), not assumed equal
to visible length. The native cached-extent query supplies exact
allocated spans for the future native runlist certificate; the VFS
read/write limit and mtime/ctime remain native logical size/timestamps.

For page-aligned lengths use the ordinary complete relative bijection
and interval exchange. For partial EOF use the established matched
terminal pair invariant, selected from the actual mount's verified
logical remainder, not any global module flag or externally supplied
block address. Both original terminal blocks can only exchange with
one another; neither partly visible physical allocation may become
fully visible in the other owner's ordinary VCNs. Their exact hidden
suffix bytes remain in their original physical allocations. A partial
geometry reserves the terminal slot, so a 2048-page reserve allows
a 2047-page staged window. Both modes retain the whole selected vector
CRC and full native owner/bitmap/FILE validation, plus the same
DATA-completion/fence/decision/fence ordering.

Borrowed source at EOF needs special care: logical pagecache slack is
zeroed and must not be modified to match physical slack. Compose one
separate 4096-byte physical last-page view from the exact visible
pinned folio prefix and the exact existing destination suffix, then
hash and submit that same composed page. All earlier full pages are
borrowed as in #53. The staged-source mode instead overlays the
destination suffix into its existing private snapshot. No full-size
borrowed payload allocation is reintroduced; the batch header has
one additional 4-KiB EOF buffer (alongside the previous CRC table).
No new speculative I/O, no smaller CRC or fence.

**Scope:** fixed, explicitly enrolled, fully initialized and preallocated
nonresident uncompressed files on disposable 128-MiB synthetic volumes,
target up to 8192 pages and reserve up to 2048 pages. Target and reserve
must have the same valid remainder (including both aligned); partial
reserve needs at least two allocated pages. A future general S/F
router could handle a mismatched terminal via a differently qualified
allocator or in-place DATA redo, rather than exposing hidden bytes.
This stage is not that router, file growth, sparse/resident/hardlink
support, unrestricted allocation, automatic real-media enrollment or
a shipping driver. No crash qualification and no production defaults.

## One actual binary, 9 independently created ordinary volumes

The same exact module SHA256
`a832ac732729b25302ef75f52017de5d4991fae4bcc7becd84a4144316fae113`
was loaded for every case, without regeneration or rebuild by geometry.
Use two genuinely fragmented initial native layouts, with three target
and two reserve physical extents and separate versus shared native FILE
groups. Each case performs eight genuine pwrite and six fsync calls over
two writing mounts, plus two separate clean no-edit reopens, controlled
decreasing SI clocks, and an independent stock ntfs3 read-only handoff.
Logical visible bytes and native runlists, SI mtime/ctime, private
replica groups, guards, exact committed checksum vectors and all
unrelated bytes follow an independent literal physical reconstruction.

| Actual allocated target/reserve pages | Exact logical tail | Source mode(s) | Durable selected page counts |
|---|---:|---|---|
| 1537 / 47 | aligned | staged and borrowed | 46,23,23,23,23,23,23 |
| 4099 / 83 | aligned | staged and borrowed | 82,41,41,41,41,41,41 |
| 1537 / 47 | 37 bytes | staged and borrowed | 2,2,1,3,1,1,1 |
| 4099 / 83 | 777 bytes | staged and borrowed | 2,2,1,3,1,1,1 |
| 4099 / 2048 | 2049 bytes | borrowed wide | 2,2,1,2047,1,1,1 |

For the partial fixtures, initialize the *fresh synthetic* allocation
slack of both original terminal clusters with deliberately different
nonzero byte patterns, before normal mount. Native visible starting
files still match the exact logical oracles. Each partial fixture writes
across a real native run transition, overlapping EOF writes, and
reads the exact final byte range including EOF. The wide case
overwrites 2047 physical pages ending in the partially visible final
cluster in one selected window. Both terminal physical suffixes
remain byte-for-byte unchanged, not merely coincidentally zero.
All five partial fixtures explicitly verify ordinary pwrite at exact
EOF refuses growth on each of four mounts. The full **128-MiB** image
after normal close matched its independent byte oracle in every case;
stock ntfs3 reads both complete native files with their exact lengths
and leaves the full image unchanged.

## Concurrently mounted mixed geometries

Loaded that same module body once in an ordinary guest containing two
separately generated 128-MiB images: aligned 1537/47 and partial
4099/83 (777-byte tail). Independent pinned registration digests supplied
in reverse order; each mount looks up its own native control file,
validates native owners, logical size and actual extent basis. Eight
ordinary root lookups, alternating mount order and per-volume pwrite/
fsync, unmount one while reading the peer, and two cold no-edit reopens
per mounted volume. Six fsync and eight pwrite **per file**. Different
logical sizes and SI clocks, both reserved files hidden, EOF growth
refused on both. Both post-close native images match the independent
generalized physical oracle exactly; both stock readonly full-file
handoffs succeed.

In total **11 native volumes**, 88 successful pwrite, 66 fsync, 44
ordinary RoadNTFS mount cycles, 11 stock read-only readbacks, all
complete expected images. Both logical-geometry code paths run in
the same binary and, in the mixed pair, the same loaded module.
No performance comparison is inferred from this deliberately
functional stage.

[Full verified results](native-results.json).

    python3 research/s-logical-eof/unified.py --out /absolute/new/build/s-logical
    make -C "$RK_SWAP_MODULES/build" M=/absolute/new/build/s-logical RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" modules
    python3 research/s-logical-eof/positive.py --s-module /absolute/new/build/s-logical/rust_ntfs.ko --borrowed
    python3 research/s-logical-eof/positive.py --s-module /absolute/new/build/s-logical/rust_ntfs.ko --staged
    python3 research/s-logical-eof/dual.py --s-module /absolute/new/build/s-logical/rust_ntfs.ko
