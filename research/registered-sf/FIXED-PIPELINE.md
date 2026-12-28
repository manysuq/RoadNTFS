# Bounded fixed DATA+SI pipeline in the unified registered S/F module

This is an opt-in synthetic-image experiment, not a production driver.
The default still selects the original kind-1 F4 route. The new
`joint_fixed_pipeline=1` selects kind 2 for F transactions; the original
RTL5 reader rejects this new kind. S uses precisely the previous route.
Unclosed selected F (either kind) still explicitly refuses mount.
**Do not use on real media.** No new interrupted-operation guarantee.

## Why this change, and why not one barrier?

PR #27 retained one durable F decision and delayed native HOME but
drained before the next admission. PR #31 paired the preceding HOME
with the incoming WAL fence in a *separate* F-only format; PR #47's
F-only two-bank v4 subsequently added native SI and got close to stock
on one workload. The current #60 canonical registered S/F code was not
that pipeline: it issued five fences per F, two before and three after
the durable decision. We bring the predecessor-HOME/WAL idea into the
canonical S/F path, preserving its actual mixed native ownership proof,
full current MFT/bitmap census, EOF handling, native SI and selected
checksum vector, rather than resurrect a separate driver or compare
different historical runs as if matched.

One fence for both the WAL body and its committing selector is not
justified on this device interface. Until that fence completes, the
selector can persist independently of its WAL. A checksum-invalid latest
body alone cannot distinguish an incomplete unacknowledged operation
from damage to a previously acknowledged one; accepting an older
generation unconditionally changes the corruption/availability contract.
No atomic multi-page device-write assumption is introduced. Every new D
follows durable OLD+NEW payload; its own publication remains fenced.

## Protocol and invariants

All native coordinates are independently derived from the checked
enrollment and complete current/future mapping. Full OLD+NEW physical
pages include hidden terminal slack, if present. A bank is selected only
by content generation parity. Native SI groups remain independent of
layout generation. An immutable pending record is bounded to one F
transaction (at most four pages), and C may trail the current D by at
most 32 decisions. The mount lock serializes all steps and worker drain.

1. For a fixed write, drain a prior S before using any native coordinates.
   For a prior F pipeline decision, examine its complete retained OLD+NEW
   bank and confirm that all DATA HOME pages and native FILE groups
   exactly match its immutable afterimage. The next old bytes are read
   from this verified native state, including on an overlapping write.
   This is a coherence check, not a durability inference.
2. Run the existing independent future parser proof, whole live census,
   full old/new FILE encode and full CRC update. If C lags a prior F,
   C's reconstructed native layout must be the same; use the independently
   regenerated previous selected FILE and compare it with actual HOME.
   Do not compare latest timestamps to an older checkpoint's bytes.
3. Submit the new WAL in the *other* bank, complete all writes, then
   **fence A**. Since the previous F completed all native DATA and FILE
   HOME before its ACK, A also makes that entire preceding HOME stable.
   It leaves the previous selected WAL untouched. On any failure do not
   publish a new D; the existing failure latch is retained.
4. Publish both replicas of D, referencing the actual last durable C,
   previous D tag, current/prior layouts and complete checksum vector.
   **Fence B**. Only after B complete may this transaction alter HOME.
5. Issue and complete newly selected native DATA and FILE HOME (including
   SI) and check the exact new FILE bytes. No stable claim for HOME yet.
   The logical DATA is coherent before the fsync returns, preserving
   ordinary cached/refault reads without a new overlay. The D and both
   physical images in WAL are already durable. Retain the immutable
   pending F until a later transaction's fence A or an explicit drain.
   The state publication and error handling remain under the same lock.
6. A timer, depth limit, S transition or normal close drains F: validate
   exact WAL, DATA and FILE HOME again; flush HOME; publish C and flush C.
   Only then progress to an ownership-changing S or close/clear the
   native dirty guard. The original C/H replication and ordering are
   retained. No unbounded log, no accumulating pending payload, no
   conditional flushing based on mere completion.

The pending native state between ACK and a later fence is deliberately
not a stable checkpoint. D always contains the latest selected logical
afterimage evidence, and C names an actual stable native checkpoint.
For a run of F, base layout must equal current layout. An earlier C
requires no cumulative redo chain: immediately before D(g) is even
submitted, all HOME for D(g-1) has completed and been fenced.
If D(g) was fully published but its HOME is not yet stable, its own
bank remains selected until a succeeding decision is durable. If the
alternate bank is being overwritten, it does not contain the currently
selected transaction. Unchanged pages belong to the previous native
state; affected pages have full before/after images. The bounded depth
ensures the original C/D relation remains representable. Clean c==d
still verifies the full native DATA vector and exact fixed NEW.

These ordering arguments explain the candidate format; they are not
a qualified interrupted-operation recovery implementation. In particular
the existing open F refusal remains in place. A later *independently
qualified* replay path must verify the live guard, selected and
predecessor record, immutable map, OLD/NEW full payload CRCs, native
FILE groups (previous selected or next permitted sector states), entire
prior/current DATA checksum vectors, and full census before performing
a forward replay. It must not infer lost acknowledged data from damaged
records or publish C/CLOSED without completed persistence. Until that
work is permitted and verified, this feature is an experiment measuring
ordinary clean operation; no production recovery claim is made.

## Ordinary qualification plan

Same candidate binary with serial F / wave F / pipeline F / stock ntfs3.
Matched sparse and dense starting MFT images, 64 x 16 KiB, identical
per-write fsync and final native drain. Count actual all-device flushes,
not just operations in the timed path. The optimistic predicted counts
are 325 -> 137 (128 write-path fences, two full drains, initial/final
session overhead), not one per write. Both native DATA/EOF, SI, volume
bitmap, all unrelated bytes, independent exact complete 128 MiB Road
postimages, plus a separate stock read-only reopen. The independent
model predicts distinct kind-2 D pages and fewer C publications;
it does not copy observed control bytes into the oracle. Also exercise
ordinary mixed paths, capacity fallback, overlap/partial EOF, native
fragmentation, different density and staged wide S, including clean
multi-mount. No simulated failure, crash, cut, or real disk tests.

## Development gate: clean remount caught a real defect

The first completed timed candidate passed 24 same-module timed cycles,
full exact postimages and external stock read-only reopens. The ordinary
RoadNTFS remount regression then correctly refused the closed image after
three fixed transactions: the pre-existing last-WAL validator accepted
only kind 1. Its closed-session caller already verifies the full selector
and matching durable C. The correction admits kind 2 in that **same
exact** OLD+NEW checksum and native-home validator; all bounds, CRCs,
full data verification, and the explicit unclosed F refusal remain.
Do not count initial timings as qualification of the final binary.

The additional functional gate must cold-read all logical bytes after
each normal fsync, including physically selected pages while C lags.
The test requests clean page-cache eviction and checks actual kernel
refault witnesses for the affected pages, not merely a successful read
of still-cached bytes. The separate worker test uses a normal short
checkpoint timer; waits for actual worker checkpoint completion between
four partial/overlapping/terminal writes, and verifies complete native
bytes and the independent closed image. Neither uses interrupted I/O.
