# Native COW extent exchange: format translation gate (not a driver)

Independent checkout at fc126e3. Only test module added to parser.rs;
no production Rust/C, Kbuild, kernel module, actual native write path,
host mount, or device operation. Native fixtures are private ordinary
64MiB regular files generated through mkntfs/ntfscp, no source changes.
The changed MFT pages and interrupted checkpoint exist ONLY in separate
RAM arrays inside tests. No modified native volume persisted to disk.

## Implemented format gate

A whole-file exchange of equal-size, exactly initialized, allocated plain
unnamed nonresident DATA between an ordinary target and a reserved pool:
currently strict 4KiB clusters/512B sectors/1024B records, 128KiB each,
no sparse/compressed/attribute-list/streams, no hard links. Source attr
types resident SI + one FN + optional security descriptor or native EA
pair, exactly one DATA. Source ownership proof through existing
`verify_write_mapping`, global metadata + MFT/volume bitmap proof through
`namespace::metadata_audit::prove`. Each raw page loc through `mft_block`.

Copy ONLY donor's mapping pair bytes to destination while maintaining
destination attribute instance and nonresident header. If mapping byte
length differs, relocate checked tail and adjust used size, keep other
attrs and header unchanged (except used size and USA), seal full record
via existing `seal_usa`. Shared page combined in RAM, both records
fixed and resealed separately. Id/sequence/Lsn/link count and SI/FN/EA/SD
bytes preserved; all neighboring records exact; unchanged whole
remaining raw image including allocation bitmaps. New maps independently
verified exclusive allocated ownership and exact complete logical bytes.
A separate small literal RAM NTFS parser (no production read/decode
helpers) reads boot MFT LCN, fixes USA, maps MFT DATA, decodes signed
mapping pairs and reads full physical payload, verifies both swapped
maps and bytes after every exchange.

Real test data:
- Native contiguous fixture MFT64 target,65/66 pools share one physical
  page. 3 exchanges through both pools, id/record content preserved.
- Existing stock-native prepared real fragmented target MFT36 32 runs,
  pool64/65 1 run. 3 exchanges including 32→1 and 1→32 mapping, attr
  168→72 and 72→168 bytes, different MFT pages and preserved resident EA.
- An ordinary interrupted checkpoint with just first distinct page
  written (valid USA) creates native crosslink; existing ownership proof
  returns EUCLEAN. Reinstall exact both before pages in RAM, normal
  ownership/proper old map restored. This motivates earliest-before
  overlay for recovery, not running native resolver against mixed raw.
- Actual $Volume primary + $MFTMirr raw record3 dirty postimage constructed
  in RAM on both fixtures. Boot mirror points to one wholly allocated
  4K run in record1, primary/mirror distinct pages. Both flags0→1 with
  USA resealed, neighboring bytes exact. Ordinary RoadNTFS open refuses
  dirty, explicit recovery parser can defer clean check. Reinstalled
  exact clean RAM preimage. This is format translation, NOT proof
  of durable bootstrap transitions or native recovery.

Initially the test asserted FILE_NAME duplicate logical size equals
authoritative DATA. Native ntfscp fixture reports duplicate logical size0
while DATA allocated/initialized/logical128KiB (confirmed ntfsinfo).
Target from native ntfs3 has updated duplicate. Preview preserves all
existing FILE_NAME bytes, does not invent metadata repairs or claim
duplicate-size consistency. Production COW admission must choose exact
accepted native metadata tuple and document timestamp behavior.

No stock ntfs3 mount or native libntfs readback of altered data. A sealed
anonymous RAM fd for read-only ntfscat baseline is rejected by ntfscat
mount-status path check; no force override. Independent literal parser in
RAM provides separate byte oracle, not Windows/native mount validation.

## Evidence/reproduction

`scripts/cow-native-preview-fixtures.py` creates only new dedicated temp
fixture directory; fails if already exists; checks exact source SHA.
Retained fixtures and executable in tmp, no large binary added to Git.
Timestamps/volume serial vary on regenerated native fixture; in this run:
- contig.img SHA256 384f1e9ae99ae877dbc763fd75277c16260169136ac31848182523973d050886
- fragmented.img SHA256 5da37b99c361e3469a835c810bf50e12e8dbc5500440caf3f59a564a585df11c
- original M7 seed-32 SHA256 3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961

These SHA unchanged from creation through all tests (copy-on-RAM changes
only). `rustc --edition=2021 --test -O parser.rs -o tmp/cow-native-preview-tests`
then `tmp/cow-native-preview-tests --nocapture --test-threads=1 cow_native_preview`.
3/3 tests PASS, six native exchanges, separate byte oracle, both dirty
page constructions. Log tmp/native-cow-preview-tests3.log. No performance
measurement, no claim of actual driver feature.

## Remaining architecture gates, not a release

The independent pure COW symbolic WAL model (roadntfs-cow-model 022b9ab,
48,003 ordinary persistence cuts plus recovery cuts) proves symbolic
protocol, not native translation. To compose the two:

1. Native durable bootstrap independent of mutable target MFT pages:
   exact old/dirty primary+mirror images, checked anchor location, stable
   MFT/boot/mirror mapping, dual control heads, entering/active/leaving/
   clean states; handle torn USA and interruption between any page,
   flush and head. Native dirty is an indication, NOT a mechanism enforcing
   exclusive private recovery; never promise native access to dirty
   private volume or forced native mount. Don't call private WAL $LogFile.
2. Bound immutable MFT postimage prefix; recovery reconstructs earliest
   old page overlays BEFORE ownership proof and any replay. Revalidate
   each owner record/sequence, no changed attrs other than runlist and
   checked size/USA, exact per-transition pool permutation, every
   referenced DATA checksum. No use of native resolver on mixed raw.
3. Whole-file map generation published with durable certificate. All
   VFS reads/writes/open handles must use new map; ordinary old cached map
   invalidation insufficient. Keep stable checked map per owner under
   serializer, no stale raw-map revalidation while pending. Pool attrs
   hidden from RoadNTFS users and outstanding operations; consider
   native visible reserved storage/security semantics. Keep prior physical
   versions pinned until durable tail; no reuse based merely on home
   completion, power-loss cuts during prefix/suffix transitions.
4. Dirty native metadata handoff tested independently in private QEMU
   including stock ntfs3 cold reopen after exact clean, replay-recut
   each bootstrap/home/tail/clear phase. No actual COW metadata write
   integration is approved/proven by this gate.

## Cost/choice

Conventional DATA redo 128KiB payload +8KiB desc/marker +128KiB home
≈2.06x uncoalesced bytes; COW shadow128KiB+old/new 2×4KiB MFT pages
in WAL+desc/marker24KiB+8KiB metadata home ≈1.25x, potentially smaller
for shared page. Hot repeat DATA redo coalesces home every few records,
reducing advantage. 32KiB/cross-page ≈2.25x vs2x, 4KiB≈4x vs9x; COW
poor for small partial writes. COW ACK still two persistence edges and
more metadata payload than current DATA-only ACK. Fixed whole-file
equal-size pool lifecycle limits geometry; native handoff/range map
complexity high. Not a path to proven serial O_DSYNC parity by itself.

Recommend generalized epoch v3 WAL first for true concurrent ordinary
requests (separate peer work), keep COW as later isolated experimental
large aligned disjoint data path only after all gates. A separate
explicit normal buffered POSIX mode can amortize epochs when callers do
not request per-write durability; never silently change strict mode.
