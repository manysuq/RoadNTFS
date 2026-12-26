# RoadNTFS private immutable COW overlay root (reference model only)

New experimental architecture concept, **not an actual kernel driver or
verified speedup**. Separate from packed v1, bank v2 and buffered driver.
No real device, mount, metadata mutation or file access outside this model.
Ordinary arbitrary/torn/reordered writes between successful durability
barriers; no power-fail multi-block atomic storage assumption.

Same 274×4KiB private footprint: two fixed independent sealed selectors
and 272 pool blocks. Max 224 live target postimages, max32 changed blocks
per epoch, 48-byte rich entries (owner/MFT sequence/logical byte range,
physical HOME, pool slot and DATA CRC); root + continuation pages are
immutable, chain-bound to the selector's independent root fingerprint.
Max82 entries/page; max3 actual pages at 224 entries. Conservative limit
4 pages for verifier. Trusted fixed nonresident native mapping is
represented by a separate literal synthetic Authority; this model does
not prove actual NTFS metadata/maps.

Allocation is reconstructed from the **selected exact reachable closure**,
not a mutable free list. Old root pages + current DATA slots remain
immutable until new selector durable. The new map shares unchanged
postimages; only changed DATA and freshly encoded map pages allocate from
the complement. All capacity/identity/disjointness/generation checks
before writes. New DATA + map page completion -> FF -> independently
sealed alternate root witness -> FF -> publish+ACK. Old-only unreachable
pool blocks may then be reused, no separate tail or intermediate HOME
write. Max224 live chosen to reserve worst current+draft: exhaustive
114032 feasible live/update/new-count tuples, peak **262/272** pool blocks
(227 current +35 draft). No fit by count => no writes/ACK; caller must
explicitly drain whole selected map, stable HOME FF, alternate clean
root FF, then retry. No background drain in this minimal model.

Recovery reads both witnesses (read error is not torn), selects monotonic
adjacent generation, validates all exact selected map pages+fingerprints,
owner/logical/native map, distinct DATA/map pool occupancy, all selected
postimage CRCs BEFORE HOME. Valid selected witness with missing/corrupt
map/data fails closed, including locally resealed map with mismatching
parent fingerprint and fully resealed alias. Stale root/tree not
required. Latest witness seal loss itself retains ordinary terminal
ambiguity as existing strict redo, no arbitrary bitrot claim.
Warm selected root/clean witness always stabilized with successful FF
before reusing any selected-complement space. Model demonstrates both
unguarded warm-root and warm-clean counterexamples (prior durable root
becomes unreadable due to reuse). Clean drain writes only latest exact
postimages to verified HOME, FF, alternate clean root FF. Later native
writes are not replayed over by stale private data. No claim Windows
automatic private dirty recovery.

## Evidence

8 tests PASS (cargo test --release --offline), fmt/clippy -D warnings
clean. 730 arbitrary data/map/selector cuts through ten reuses; all
cold retries additionally perform exact native-equivalent HOME drain and
verify entire HOME state. 73 independent HOME/clean recuts. Full 224
live, 32 overwrite old-free proof (3 map pages/262 peak), distinct-target
no-fit refuses before any writes, full drain recut exact. Active chain
metadata/data CRC and EIO fail closed, stale chain corruption/EIO ignored,
warm selected active/clean guard exceptions, partial RMW across
independent ownership, exact generation/plan refusal. Actual C/VFS/
no_std heap workspaces, kernel locking, block I/O, native mapping proof
and real QEMU evidence are **not implemented**.

Cost of same logical hot sets, including final HOME+clean, not wall
time: 16×32 blocks =4616 sectors/34 FF (same bank v2; no serial parity
architectural breakthrough). 18×8 blocks same targets =1512 sectors/38 FF;
128×1 block same target =3088 sectors/258 FF with no whole-bank
amplification. Mixed/hot/partial benefit depends on real queue and
checkpoint behavior. Generalizes whole-bank mode to independent owners
and variable same-size ranges, but requires substantial actual proof
and matched benchmarking before considering adoption. Strict two-edge
contract is preserved; no intentional weakening.
