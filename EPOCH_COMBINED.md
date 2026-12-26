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

## Matched actual cross-owner benchmark (48/48)

Combined normal verified SHA256 5aebd9d731c27f9b6f165cc175b19176ffb164cd66f192f128b4c8ce5c82f6b5,
unchanged before/after. Both native-prepared two-file A2 seed hashes
unchanged (see REDO_EPOCH_A2.md). Six independent randomized rounds
each 1/32 target runs and four modes. Second file always one native
physical run. Distinct filenames/owner records, same logical first
32KiB range, same exact request patterns and two original concurrent
O_DSYNC FDs. Each caller explicitly fsync+syncfs. First is first write
to warmed files (includes first map proof, NOT cold media). Warm pair
wall starts barrier release through both joins, per-caller latency
included. Sustained16 pairs, final close/umount/drain included, independent
stock native RO verifies both files in every sample. Exact raw image
outside DATA/private journal in redo modes; native normal metadata
side effects allowed but same DATA maps/content/volume bitmap/anchor.
Native in-place crash atomicity not claimed equivalent to private
whole-epoch recovery. CSV:
results/redo-kernel-a2-multiowner-matrix.csv SHA256
8503575a14b1508eeb89c6832b59a3f743a4b87ac06a1df3faa92c651011e54c.
Full chronology tmp/combined-multiowner-matrix.log, sample logs retained,
tmp/multiowner-bench-suite-0xn4_n5p. Exact all 48 samples, none discarded.

Medians (milliseconds):
| target runs | mode | first pair | warm pair | sustain16 + drain | sustained per-ACK p95 |
|---|---|---:|---:|---:|---:|
| 1 | v3 singleton | 28.081 | 12.104 | 231.841 | 15.337 |
| 1 | A2 group | 22.070 | 7.880 | 152.421 | 10.343 |
| 1 | A2 bundle | 24.328 | 8.130 | 148.057 | 10.055 |
| 1 | native ntfs3 | 23.005 | 6.587 | 109.196 | 6.737 |
| 32 | v3 singleton | 26.680 | 13.299 | 233.460 | 15.676 |
| 32 | A2 group | 23.328 | 7.432 | 160.276 | 10.776 |
| 32 | A2 bundle | 22.750 | 7.247 | 149.922 | 10.742 |
| 32 | native ntfs3 | 22.489 | 6.112 | 106.149 | 6.791 |

Every group/bundle sample exactly18 realized distinct-owner groups,
36 members, not assumed by timing; every bundle sample actual18
bundles and zero large fallback. Actual median sustained Device diskstats:
- v3 singleton write IO171/227, sectors3656/3656, flush82/82.
- group write IO123/179.5, sectors3528/3532, flush50/50.
- bundle write IO123/179, sectors3528/3528, flush50/50.
- native write IO205.5/307.5, sectors2660/2580, flush97/97.
Combined delivers materially fewer flushes/write requests than native,
but more written sectors (private DATA log+home), and overall still
slower. No hardware throughput inference.

Median of matched per-round ratios (not ratio of medians):
- group/v3 warm .623/.603, sustained .659/.685, 6/6 faster both.
- bundle/v3 warm .637/.618, sustained .644/.657, 6/6 faster both.
- bundle/group warm .973/1.001, sustained .981/.945 (5/6 faster in
  each sustained layout, modest/variable benefit; no general warm win).
- group/native warm 1.208/1.225, sustained 1.386/1.494.
- bundle/native warm 1.259/1.170, sustained 1.361/1.450.
  In layout32 one severe native sample outlier (sustained ratio .123,
  warm .250 for bundle), retained honestly, no overall parity.
  1/6 faster native in layout32 group/bundle; 0/6 in layout1.
  Severe singleton layout32 sustained outlier also retained
  (bundle/v3 range .106-.726).

Conclusion: substantial strict actual cross-owner speedup (~1.5x group
vs v3 single on this concurrent workload), noticeably closer to
native than earlier single/same-owner sustained matrix. Not parity;
warm gap ~1.17-1.26x paired for bundle, full drain ~1.36-1.45x.
Maintain same per-ACK durable certificate protocol and explicit
opt-ins. Next bounded multi-caller queue A3 and exact log-only direct
BIO payload completion (no marker/durability changes), isolate both.
