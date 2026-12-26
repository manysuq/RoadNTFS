# Combined A1b + A2 verified experimental baseline

Separate clone without mutable hardlinks. Base A1b timing `46fa893`, A2
original `052fc175600a8231fda837abcb8d9bf447f59e44` merged as `5e94307`;
A2 benchmark source `70de2fc` and independent field schema `90cb5694`
merged as `91cde9d`/`cac9498`. Both include discrete warm-recovery guard
`3b2aaaa` (`a831726` on A1b). Exact A2 per-owner FFI replan and standard two
inode/invalidate locks; optional A1b separate bounded completion workspace
and explicit before-I/O large fallback. Both flags independent and
same-superblock/reconfigure guarded. No disk format change: v3 cert
per-member owner IDs; current binary replays distinct-owner certs even when
admission flag is off, older A1-only binary rejects pending cross-owner
certs (clean native handoff only after private replay/drain). No host device,
mount/module installation or external publishing.

## Final actual artifact

* `tmp/combined-model.log`: 145/145 pure parser/redo tests, 2 historical
  ignored. Exact current merged module warning-free `tmp/combined-kbuild.log`
  Kbuild/MODPOST/BTF. SHA256
  `5aebd9d731c27f9b6f165cc175b19176ffb164cd66f192f128b4c8ce5c82f6b5`.
* `tmp/combined-multiowner-bundle-suite.log`, root
  `tmp/redo-multiowner-bundle-suite-1zi5ltiw`: actual both flags combined,
  mismatch of either flag live refused, exact identical reattach works.
  Native prepared private seeds owner36 seq1 and owner79 seq1, different
  exact maps and same logical offset. Both original pwrite O_DSYNC and
  explicit fences ACK, one two-owner cert+CRC postimages, old raw HOME at
  abrupt cut, exact native NEW after recovery without new admission flags.
  Selected second-member payload and marker WRITE faults give both EIO/no
  split/old; postflush actual both payload WRITE issues before either
  completion, both complete→payload FF0→sole cert→FF−5, both EIO but valid
  complete unacknowledged epoch exact NEW after replay. Background worker
  home WRITE EIO after both ACK leaves15 new blocks/1 old; tail EIO16 new
  with retired0 retained; both exact native recovery. Reverse-order 16
  pair clean wrap had 15 actual cross-owner groups/15 bundles (one pair
  singleton), exact 32 records/home/native. Four caller stress 8 actual
  total bundles incl4 distinct-owner groups, all exact; flag-off A2 control
  distinct owners never grouped and zero bundles. No assumed grouping.
* Independent raw/trace verifier in separate reviewer repo commit
  `b79a565`: native ntfsinfo/ntfscluster both owners and exact physical
  targets, literal CRC and certificate ordering, all unrelated raw bytes,
  selected sectors/errors and actual issue-before-completion trace, old/new
  mixed home, every final native result and control PASS.
* `tmp/combined-sameowner-bundle-suite.log`, root
  `tmp/redo-epoch-bundle-suite-vs0kzrqs`: repeat full A1b same-owner options,
  power cut, payload/marker/postflush/worker/tail recovery, clean wrap,
  >32 payload-block fallback and overlap-control on exact same merged
  module, all native/raw exact. Warm recovery guard retained and model
  tested, actual prior warm/first flush fault proof in original branch.

Next `scripts/epoch-multiowner-bench.py --modes v3 group bundle native`
uses the exact separately retained A2 prepared seed hashes, matched same
application calls, six randomized repeats×two layouts×four modes, actual
cross-owner and bundle counts, full close/unmount drain, independent maps/
allocation bits/native readback. No performance claim until complete.
A3 N-caller bounded queue and log-only direct BIO separate future branches
from this exact baseline (no simultaneous timed work or driver rebuild).
