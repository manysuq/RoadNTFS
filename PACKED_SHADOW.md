# Experimental packed v2 witnessed shadow retirement

Independent no-hardlinks clone based on `b6dc598` (verified old v1 pool-batch
branch, retained unchanged). New explicit **incompatible format** of the same
274×4096-byte private anchor; still fixed-map strict DATA overwrite only, not
native NTFS `$LogFile`, not production/real-volume suitability. All code and
proof here on ordinary synthetic private regular-file QEMU images only.

## Contract and persistence protocol

The newest visible value of every written physical DATA block is either in
stable HOME or in an exact, durable live full postimage. Complete epochs only.
A retired prefix is shadow-covered if **every** target in every retiring
postimage has a later already-acknowledged retained full postimage of exactly
the same physical block, native owner/MFT sequence and rounded logical block.
Partial writes use the latest full-block RMW postimage; untouched edges are
not discarded. Fixed-map admission and independent native plan/ownership
reconstruction on recovery are unchanged. Disjoint/insufficient coverage or
no-fit falls back before any extra retirement I/O to ordinary full drain.

The prior format cannot safely distinguish missing terminal suffix cert from
an uncommitted attempt when HOME was omitted. Therefore v2 uses distinct
`RNTFPT02`, `RNTFPC02`, `RNTFPH02` magic/version2 and requires
`experimental_redo_packed_shadow_format`. An alternate sealed tail stores the
retired epoch/member/payload cursors **and** required retained head point at
bytes120..143 plus ordered exact certificate CRC32C fingerprints at144..199
(unused zero). Each fingerprint binds canonical cert fields+header CRC, which
binds each exact member plan and full data CRC. Required chain gaps, absent or
invalid terminal cert, bad required header/data or map errors fail closed
before any HOME I/O or reuse. A newer valid tail must preserve overlapping
unretired witness entries and exact prior intermediate head, with both current
and old live-member/payload/directory limits checked. Normal retirement trims
only the witnessed portion whose HOME is stable; full drain clears witness.
The guarantee is ordinary honest-flush power-loss/error recovery, CRC-based
corruption detection (not a cryptographic proof or arbitrary loss of all
witness/tail copies). Optional newer torn/uncommitted terminal candidates
remain distinct from the *required* suffix. Post-ACK total marker loss outside
the required frontier is the existing fundamental ambiguity, not silently
reclassified as a safe recovery of that lost ACK.

`experimental_redo_packed_shadow_retire`: standalone tail publication only
when entire chosen old prefix is covered by independently durable retained
suffix. No HOME write or HOME flush required for that case; alternate tail
write then FF, only after success reuse old directory/pool. A valid warm tail
still gets unconditional recovery stabilization FF **before** replay/reuse.
Old tail surviving failure leaves all prior records available. Full-ring
admission first verifies actual post-retire fit so no unnecessary tail FF for
max258.

`experimental_redo_packed_shadow_fuse` also requires retire policy, not the
old HOME-fusion flag. Compute coverage **before drafting**; cannot use the
new request as proof that any old record may be retired. New payload fits the
OLD free range. After its ordinary payload FF submit validated alternate tail
(required pre-existing suffix) and new cert, wait both and FF. Either can
persist alone: old/new tail × absent/valid new cert all recoverable. Only
successful final FF publishes the new live epoch and retires old. No retry or
split fallback after I/O error. Standalone and fused coverage validate the
canonical cached headers, data CRCs and certificate fingerprints before any
publication. No active snapshot ownership overlap; worker under serializer,
finite low-traffic rearm and wake/latch. Shadow fusion does not reset a retained
suffix's existing age timer. Final unmount/recovery always ordinary full HOME
flush + durable tail clear, never shadow-only handoff. Old v1 pool-batch flag
explicitly refused in v2, not silently substituted. Legacy v1 project untouched.

## Proof and preserved artifacts

Arch guest 7.3.8, no host module load/mount, no real device/Data, no system
settings. Full Rust parser/core **171 passed, 2 historical ignored**, normal
Kbuild/MODPOST/BTF clean. New actual core standalone 12 tail cuts +1080
recovery recuts, fused156 cuts all four publication outcomes +156 warm guard
recuts, repeated40 serial wrap/reuse, exact partial full-image edge coverage,
required list inheritance through partial ordinary retire, disjoint/owner/seq/
logical mismatch and nofit no I/O, cached material corruption and required
terminal/header/data fail closed. Independent peer model25 PASS /2440 new
cuts/recuts including internally consistent wrong retained fingerprint,
intermediate witness bounds and warm lone-publication recuts.

Normal module SHA256 `3c794739fef7e72d330a7bd9f5e585ea35c12e95e3424d282d11ff58c7f04e82`,
`tmp/binaries/packed-shadow-normal.ko`, restored byte-identically.
Test-only delayed SHA `fdb8fcb9dfbf4f3b29f9dea5ed2b13c42c04ef70c7860f44811d55e4cb239b52`,
`tmp/binaries/packed-shadow-delay-test-only.ko`, bounded deterministic group
rendezvous/trigger only for correctness, never timed.

- `tmp/redo-packed-shadow-normal-suite-l9uxrx87`: 256 original ACK members per
  ordinary clean case; small4 shadow retires/200 covered postimages; wide6/864;
  fused wide7/816/3 actual fusions; rounded partial13/558; full raw/non-target
  bytes and native after clean exact. Counts are retired **logical postimages**,
  not actual physical sectors saved (normal merge already coalesces duplicates).
  Actual reciprocal v1 reader/init on nonzero v2 and v2 on nonzero v1 refused,
  entire private clones byte-identical/no positive writes. Explicit format,
  same-SB policy, remount and unsupported pool flags refused.
- `tmp/redo-packed-shadow-delayed-suite-7gz5wc3_`: actual standalone second
  group payload/cert/shadow tail72/8/8 sectors, FF0×3, raw HOME unchanged after
  both groups ACK, selected tail epoch1 and required exact group2. Bit-corrupt
  required cert, header and data on separate private clones all EUCLEAN/no
  positive WRITE/byte-identical refusal. Worker tail WRITE and FF errors no
  HOME, both prior durable pwrite ACKs retained; same-device warm guard before
  HOME. Fused same/crossowner and full→rounded-partial (same/crossowner) third
  group [72 or200,16] sectors, FF0×2, raw HOME original, required group2 and
  optional new group3 full exact. Actual payload/FF1 error oldtail/absent cert,
  tail WRITE fail oldtail/newcert, cert WRITE fail newtail/absent cert, FF2
  error newtail/newcert complete unacknowledged; all four actual combinations
  native exact, no split retry, required earlier ACKs preserved. Warm guard
  first FF before HOME. Disjoint actual ordinary HOME [72,8,128,8] sectors,
  FF0×4 and zero shadow; 40 groups/320 ACK, actual directory+pool wrap, raw
  HOME original, tail38/member304, required39/member312, optional40, exact
  native replay. Independent literal raw/CRC/physical plan/trace checks PASS.
- `tmp/redo-packed-shadow-max-suite-f0z2uhfw`: full258 previous epoch cannot
  shadow, new 8×(128KiB−17) rounded256 postimages only after mandatory old HOME
  and tail stable. Exactly four FF positive sectors [2048,8,2064,8], witness
  empty, old raw full prior exact, new partial first7/last10 bytes each lane
  retained, native final exact. Independent peer max verifier PASS.
- Independent raw literal verifier peer `ece641e0`; independent separate pure
  model and source review. No claims of Windows crash journal replay or general
  native interoperability without private recovery/clean final drain.
- Diagnostic smoke20 all exact `tmp/packed-shadow-dsync-bench-suite-cplx_0l0/`
  high-entropy O_DSYNC-only, four repeated workloads + real disjoint 4KiB walk,
  all v2 policies same normal binary. It measured actual fewer sectors/flushes
  in several shadow cases but elapsed mixed; no qualified performance claim.

Next benchmark: randomized six rounds across layouts1/32 and five workloads,
adaptive v2 policy-off vs standalone shadow vs fused shadow vs stock native,
identical high entropy and O_DSYNC return + final durable drain. Report true
actual shadow counts/IO and preserve all timings. Strict same-size DATA
old-or-new adds a guarantee not generally supplied by native in-place DATA
overwrite; equal successful durable return in matched workload does not imply
identical full-write crash atomicity. No fake parity or weakening barriers.

## Qualified 240 matched O_DSYNC-only rows

`tmp/packed-shadow-dsync-bench-suite-h1j5jtj0/matrix.csv` SHA256
`5b0514d98a7bc9ff5498a52aa9bb4c1b92f677c88f866eaf1b4237f0295c4a04`.
240/240 exact, six independently randomized repetitions per mode/layout/work,
normal verified module unchanged, same high entropy, native successful O_DSYNC
and complete final drain. All timings/outliers retained. Disjoint walk writes
18 distinct 4KiB ranges, unlike the four repeated hot workloads.

| Work/runs | Adaptive sustained ms | Shadow ms | Shadowfuse ms | Native ms | Paired shadow/adaptive | Paired shadowfuse/adaptive |
|---|---:|---:|---:|---:|---:|---:|
| small/1 |169.360|176.006|177.542|125.041|1.031|1.064|
| small/32 |167.827|176.332|174.486|126.785|1.038|1.030|
| wide8/1 |187.011|198.020|196.530|130.349|1.072|1.057|
| wide8/32 |188.215|196.412|209.088|151.638|1.076|1.111|
| partial/1 |187.730|191.798|194.487|133.285|1.028|1.047|
| partial/32 |192.852|197.111|189.961|142.367|1.013|1.010|
| serial128K/1 |125.760|135.742|131.420|56.113|1.072|1.043|
| serial128K/32 |127.922|139.879|134.882|73.405|1.090|1.053|
| disjoint walk/1 |102.806|101.595|107.314|52.620|0.971|1.038|
| disjoint walk/32 |101.303|105.402|105.332|53.475|1.039|1.036|

**Actual physical I/O decreased but elapsed did not improve robustly.** Wide8
sustained median sectors 5184→4680 standalone /4688,4696 fused; partial3976→3584;
serial5144→4640; serial completed flushes38→37/35. Shadow physical savings are
not equal to logical covered-postimage counters. Disjoint no shadow retire in
all rows; standalone same36 flush/544 sectors. Warm serial remained ~6.2–6.4ms
versus native3.54/4.64ms, and all serial sustained shadow pairs slower than
ordinary adaptive despite less I/O. Plausible CPU overhead from repeated exact
coverage and all cached CRC validation under serializer; not measured attribution
yet. Keep v2 shadow policy opt-in research, do not claim throughput win or native
parity. Next bounded experiment: exact kernel-local CRC32C acceleration and
single bounded target-latest frontier proof, independent clones/peer gate.
