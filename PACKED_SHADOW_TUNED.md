# Combined CPU-proof tuned packed v2, isolated candidate

Combined only independently proved same-wire source changes:
- kernel packed-local CRC32C `0a01b43b5962b2a09a05b282832700ee408423fb`
  (`PACKED_NATIVE_CRC.md`, reciprocal old/new + actual optimized CPU dispatch).
- bounded reverse latest-target complete-epoch frontier
  `d8c76ae921d133dddfc9477cac9c76657fca2478`, peer actual docs
  `0be7c77ee43ce10048b583b0dc1186e6bb625e3f`: 54,225 exhaustive history
  comparisons vs former proof+independent bitmask and 20,000 deterministic
  fragmented/mixed/full-dir/partial histories, exact identity/malformed/bound
  tests. Same required suffix proof and complete CRC verification before I/O,
  no new wire format or durability semantics. Heap scratch ≤256 exact target
  records, state/snapshot under128KiB.

Clean cherry-pick `b5b3f4b7da661b7b971bacbe539f905112fae8b3` in new no-hardlinks
clone. No upstream/main/real disk changes; still explicit separate incompatible
v2 format vs original v1 and fixed-map strict DATA-only experiments. Shadow
retirement/fusion remain opt-in, earlier qualified 240 measured physical I/O
savings but slower elapsed, so these changes target CPU proof cost with no
removed validation/barriers. Prior v1 and all other local branch/binaries
preserved. Default tested QEMU CPU reports CRC flags0 (not hardware speedup).

Full model **174 passed, 2 historical ignored**, clean normal/delayed
Kbuild/MODPOST/BTF. Normal SHA256
`a3bb81d8c2f5fc50de5d0fd6a6d9e9e0893fb790f4415ad8a7ce0066c2060cc7`, bytes
preserved `tmp/binaries/packed-shadow-normal.ko` and rebuilt identical.
Delayed test-only SHA `a8457e692693f0cf1c180341b380f58764b54ec1e2d7265e9287ab348ffd34c1`
`tmp/binaries/packed-shadow-delay-test-only.ko`, never timed.

Reproved actual on same kernel and private pinned seeded regular QEMU clones:
- normal `tmp/redo-packed-shadow-normal-suite-7kk5jo4p`: four normal 256 original
  member cases (small4/208 covered, wide6/960, fused wide8/896/3 actual fusions,
  partial5/720), exact native/full raw; reciprocal v1↔v2 nonzero refusal,
  exact format/policy guards, actual kernel CRC report flags0 and software check.
- delayed `tmp/redo-packed-shadow-delayed-suite-itv4xnz6`: standalone and fused
  complete old/new tail+cert combinations, every prior ACK recoverable, required
  cert/header/data corruption refusal byte-identical/no writes, actual warm
  pre-replay guard, same/cross full+partial exact postimages, no-HOME shadow
  traces, disjoint ordinary HOME, actual wrap40 groups/320 ACK with raw HOME
  original and mandatory suffix, independent native recovery.
- max `tmp/redo-packed-shadow-max-suite-cm_wj7zh`: exact old full258 unable to
  shadow; mandatory ordinary HOME/tail before reuse and max partial256 exact
  rounded/edge bytes, four FF [2048,8,2064,8] positive sectors, native exact.
- reciprocal same-v2 old software CRC module3c794739…↔combined
  `tmp/redo-packed-shadow-crc-compat-suite-bxaj6sgw`: exact pinned input,
  loaded module hashes, full raw/native in both directions.
- separate coherent emulated Nehalem-v1 correctness-only, no timing:
  `tmp/redo-packed-shadow-crc-cpu-suite-vufqald5` actual flags4 optimized1,
  fused full→partial pending raw old HOME and exact [200,16]/2FF; old software
  v2 reader on standard guest fully recovers exact native. All timed guests
  still original default CPU, no system settings or real device access.

Peer independent literal raw/CRC/trace/native proof of both independent
components and combined roots, no shared code changes until both passed.
Next diagnostic and randomized matched high-entropy O_DSYNC-only matrix uses
same old v2 reference `refadaptive`/`refshadowfuse` SHA3c794739… and combined
adaptive/standalone shadow/fused shadow plus stock native. Same layouts1/32,
small8×4K, wide8×16K, real rounded partial8×(4K+17), serial128K, disjoint 4K
walk. Complete final HOME drain included, actual CRC/retire/fusion/group counters
and all rows retained; no broader native allocation/metadata parity or silent
weaker guarantee claim.

## Qualified combined CPU tuning: 360 exact rows

`tmp/packed-tuned-dsync-bench-suite-mh5juznv/matrix.csv`, SHA256
`5c77c47fe0a6bb399306b39f19bafbc7362009b15bd59f70eb9f6615127453e0`.
360/360 exact, six independently randomized rounds × two physical layouts ×
five high-entropy workloads × six modes. Same normal candidate/module and
pinned old v2 reference SHA; actual candidate kernel CRC flag0 in this default
emulated guest (separate optimized correctness CPU was not timed). Full drain,
old/new wire, raw/bitmap/native data exact. Retained all samples, no cropping.

| Work/runs | Old adaptive ms | Tuned adaptive ms | Tuned shadow ms | Tuned shadowfuse ms | Native ms | Paired tuned/old adaptive | Paired tuned/old shadowfuse |
|---|---:|---:|---:|---:|---:|---:|---:|
| small/1 |166.753|171.184|172.531|173.712|127.519|1.027|.993|
| small/32 |173.976|169.930|170.710|175.919|126.758|.983|1.013|
| wide8/1 |191.701|179.850|206.333|205.698|132.550|.939|1.027|
| wide8/32 |186.033|190.200|212.409|201.535|150.925|1.034|.995|
| partial/1 |188.087|189.080|196.883|193.205|132.329|1.019|.972|
| partial/32 |187.975|193.040|201.533|195.901|145.325|1.031|1.053|
| serial128K/1 |124.853|127.495|138.386|134.724|57.845|1.010|1.005|
| serial128K/32 |131.204|130.827|140.296|137.400|74.899|.999|1.002|
| walk disjoint/1 |103.066|102.681|105.528|106.294|51.887|1.005|1.016|
| walk disjoint/32 |105.115|103.340|106.765|107.067|52.690|.995|1.014|

**No robust general elapsed win** from combined CPU changes despite exact
same checksum and mathematically equivalent bounded coverage. Standalone
shadow/adaptive paired sustained wide1.129/1.101, serial1.085/1.075, physical
sectors still reduced (wide5176/5184→4688/4696; serial5144→4640; serial FF
38→37/35). Disjoint zero actual shadow. Adaptive/native paired sustained
small1.298/1.358, wide1.357/1.307, partial1.414/1.338, serial2.223/1.762,
walk1.997/1.976. Native strict return matched but not full old/new DATA
atomicity. No parity or promotion; kernel CRC dispatch and frontier preserved
as independently proofed, optional research. Remaining structural opportunity:
move shadow coverage/material validation outside writer mutex in pinned,
immutable complete payload snapshot; only publish exact witnessed tail after
relocking and validating captured prefix+suffix, without weakening checks.
