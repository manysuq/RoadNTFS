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
