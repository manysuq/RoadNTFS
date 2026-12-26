# A1b: cross-slot payload completion bundle (same v3 format)

Independent branch based on A1 `eeb1b7d` with matched A1 evidence `3672568`,
A1b source `5edc1bb`, and peer's warm recovery guard `a831726` (original
`3b2aaaa`). No host module installation, load, or host filesystem mount.
All real verification used bounded synthetic guest images as ordinary files.

## Exact behavior

Opt-in `experimental_redo_epoch_bundle` requires explicit async v3 epoch,
`experimental_redo_batch_payload`, and static or adaptive group policy. Same
superblock flag mismatch/reconfigure refused. No on-disk magic/layout change.
A clean or pending v3 volume can replay using non-bundle mode. Separate
initialized 128KiB writer-only workspace is allocated before mount exposure,
then freed after worker teardown. Existing v2, singleton, marker FUA, home
write and generic/undo batch limits unchanged.

Every group member is independently range/mapping-proven, postimage cache
filled, descriptor encoded and CRCs validated. For a group with total
(descriptor + postimage) blocks ≤32, pack the exact full-block bytes and
unique physical log addresses across its slots into one `Io::write_blocks`
completion phase. Marker addresses cannot occur in this exact slot plan;
no ordering of the payload completions is required. Existing arbitrary-plan
C helper checks distinct bounds and waits submitted I/O. Only then original
payload flush → sole ordered group certificate → marker flush. Live record
count increases after both durability edges. Any error latches and returns
to all original callers, never splitting or retrying after attempted I/O.
If total >32, select original per-member payload completion phases before
any log I/O, still one certificate and two barriers. Whole-epoch retirement,
immutable snapshot, cache/order/replay checks unchanged. Warm recovery
explicitly flushes verified pending log before any home writes (peer fix).

## Actual and model verification

* `tmp/epoch-bundle-final-model2.log`: exact final full model regression,
  143/143 tests, 2 historical ignored (see actual log); 3 new bundle tests
  include 42 persistence cuts with forward and reverse completion orders,
  32/34-block exact boundary/fallback, and nonmonotonic physical ring wrap.
* `tmp/epoch-bundle-kbuild2.log`: clean Kbuild/MODPOST/BTF, no warnings,
  module SHA256 `0ec03f14440feb9a2c98412c2386aac4b524f0c55478662df7dacf95c2dc35f1`.
  Initial object-tool warning identified a generated slice-length panic path;
  replaced it with explicit checked errors and bounded alias checks, not a
  disabled safety gate.
* `tmp/redo-epoch-bundle-suite-wpv9daah`, original and resumed serial logs
  `tmp/epoch-bundle-suite.log` / `tmp/epoch-bundle-suite-resume.log`: actual
  options/refusals, two distinct O_DSYNC FDs on nonadjacent ranges, old raw
  home after both ACKs, exact two-member descriptor/CRC/cert and native
  NEW after recovery. Actual second-member payload WRITE EIO and marker
  WRITE EIO each return error to both, no marker, old raw and native OLD.
  Actual postflush block trace: 17240+72 and 17512+72 WRITE issues both
  before either completes; both completions success, sole payload FF0,
  marker 17504+8 WRITE success, postflush FF−5. Both syscalls report EIO;
  complete unacknowledged epoch permits exact NEW after replay. Initial
  trace verifier wrongly classified Linux WRITE 0+0 flush proxies as
  payload; preserved exact fixture and corrected only zero-sector events
  with matching preceding flush status, resumed same exact module/fixture.
  Actual home EIO after both ACKs left 15 NEW +1 OLD target blocks; tail
  EIO left all 16 NEW with old tail. Both replay exact final native data.
  Actual clean 16 bundled groups/32 members with wrap and exact final
  home, native RO; actual two 64KiB full half-file callers (34 total log
  blocks) took 16 groups /0 bundles /16 large fallback, raw final cert
  binds both 16-block descriptors, exact native data/bitmap/mapping.
  Overlapping control not grouped. No native automatic private-log recovery
  or parity claim.

## Timing

`scripts/epoch-bench.py --modes group bundle native` uses the exact A1
application workload, six randomized matched repetitions × 2 layouts × 3
modes; bundle counters must match true group count, no assumed grouping.
Pending results until complete. A1b lowers completion rounds, not the two
persistence barriers. No claims beyond measured rows.
