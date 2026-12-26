# Packed v2 shadow coverage frontier (independent candidate)

Source base: 0abbc612 (qualified old v2 source). No on-disk magic/layout,
CRC/witness, checkpoint, barrier, ACK, native handoff, or option changes;
only the private coverage-search algorithm and initialized heap scratch.
No host module load/mount, no real device access.

## Equivalence

For a fixed physical DATA map, let L(t) be the latest **complete epoch**
index containing a full postimage for physical target t. Retiring prefix
[0,e) without HOME is allowed exactly when every target has L(t) >= e.
If L(t) < e, its last durable image would be removed. Conversely, every
retired image has a retained suffix image if all latest indices are at least
e. Therefore the maximal complete prefix is min_t L(t).

One reverse epoch scan visits each target's latest image first. Maintain a
bounded array of distinct targets with owner, MFT sequence and rounded
logical identity. Each new target's epoch index (and original record offset)
is a new upper bound on the retirement frontier. Every repeated physical
target must bind the identical identity, including when no prefix is
coverable; mismatch fails closed. Validate exact epoch/member/data partition
and the 256-live-data-block bound. No drafts participate. The actual
canonical cached header/data CRCs, certificate fingerprint and independently
durable retained suffix witness are still checked before **any** shadow
publication.

No dynamic allocations or large stack arrays. The additional 256
CoverItems occupy 8 KiB inside existing zero-initialized mount-owned State;
each valid entry is written before reading and the used bound resets on
each invocation. State 66,824 bytes and Snapshot 70,952 bytes under existing
128 KiB limits. Snapshot copy need not copy this ephemeral scratch. Existing
State writer serialization retained. Reverse search worst-case O(P²) over
live postimages instead of repeating O(P²) partition searches up to E-1
times. For 14 disjoint epochs with 8 targets per group, previous candidate
suffix scans perform 29,120 equality checks vs 6,216 distinct-target
comparisons; this is a count, not measured elapsed latency.

## Gate

Actual packed core focused optimized rustc tests (overflow checks enabled):
3/3 PASS. 54,225 exhaustive target-set histories across 2–4 complete epochs
compared with both the original pairwise prefix/suffix implementation and
independent bitset oracle. Another 20,000 deterministic mixed, fragmented,
multi-owner, rounded partial and hot/disjoint histories through 14 epochs
compare against the previous algorithm. Identity mismatch (owner, sequence,
rounded logical), malformed member/data partition, maximum 256 images,
256 distinct scratch entries, subsequent scratch reuse all verified.
Full former shadow crash/CRC/warm tests remain unchanged.

Kernel Kbuild, actual private guest power-cut/corruption/warm/native gates
and matched timing are pending. This branch is not a promoted runtime/
production candidate. Do not equate fewer comparisons with speedup.

## Actual independent kernel gates (completed)

Exact core commit d8c76ae921d133dddfc9477cac9c76657fca2478. Full parser
174 passed / 2 historical ignored, clean Kbuild/MODPOST/BTF. Fresh clone
initially lacked untracked synthetic images and expected payload files;
two ENOENT-only runs preserved, then exact regular private fixture copies
from the isolated CRC branch, no hardlinks and all SHA256 checked unchanged.
Full successful log tmp/frontier-full-model-complete.log.

Normal module:
9f94b37e4219be3e8951bde64739432736b49dab208e77554a17a9c9dd5011d0.
Test-only deterministic delay:
b41a322d2aefb7ad6727ed0c21bcdbbe0f51092a6e0be70d2e356ad0e26d314c.
Normal restored byte-identically after all delayed tests. Both preserved
in tmp/binaries; delay never timed.

- Normal actual tmp/redo-packed-shadow-normal-suite-akzp6m4_: 256 original
  ACK members per policy, exact native/raw final drain, ordinary/fused/partial
  and wide, format and policy refusal, no unrelated bytes changed.
- Delayed actual tmp/redo-packed-shadow-delayed-suite-zumpwl_k: standalone
  witnessed prefix, required cert/header/data corruption refused before
  writes, two standalone I/O failures, same/cross-owner fused and rounded
  partial cuts, all four independent tail/cert persistence combinations,
  dead/error/warm stabilization, disjoint ordinary HOME, directory+payload
  wrap 40 groups/320 original ACKs, exact native/private recovery.
- Max actual tmp/redo-packed-shadow-max-suite-fomf9x2v: old full258 cannot be
  shadowed by a draft; ordinary HOME+tail then next rounded256 postimages,
  raw prior+exact partial edges, 4 FF phases of 2048/8/2064/8 sectors and
  exact native final drain.
- Independent literal native maps, required-tail fingerprint chain, every
  header/data CRC/raw unrelated byte and actual block trace validated by
  review repository verifier (8e9c512); second worker independently checked
  exact wrap retained suffix and native results.

Standalone candidate not timed. Next isolated combined kernel-native CRC
and frontier candidate must pass its own complete gates and exact matched
timing before any performance conclusion. Existing qualified hardened v1
and original shadow v2 code/results preserved separately.
