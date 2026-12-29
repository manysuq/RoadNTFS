# Mount-bound native metadata transaction owner

Stacked on #91's instrumented ordinary checked synthetic path; this is a
small implementation slice of that study's proposed object/transaction layer,
not general writable NTFS. Native DATA transport, scope/census, all current
physical checks, ordinary flush and mount-refusal policy are unchanged.

## Problem and chosen slice

The existing ordinary path binds one `BoundUpdate`, a raw FILE stamp, a
compiled INDX/guard stamp and a selected locator into separate opaque C
allocations, retains full decoded candidate/future and stamp workspaces
throughout the session, and constructs the dirty/clean guard with the old
full-snapshot parser. C owns independent `prepared`, `phase`, candidate and
expected-current mutation. The two metadata page transports separately
refer to the whole private wire cohort for predecessor bytes. This is a
functional research scaffold, not yet one metadata transaction owner.

Bind the exact four object roles (selected FILE, selected external INDX,
primary native volume guard, mirror guard) in one Rust object. The object
owns the immutable coordinate and compiled mutation proofs, phase state,
exact two-page **predecessor and successor** of an in-flight transition.
The old C sink receives a const view to that pair and its old bytes under
the existing serializer; it does not produce or mutate the typed candidate.
The existing complete live cohort remains the independent expected-byte
source for actual ordinary scope comparison and full cold reconstruction;
no covered region is omitted. The typed owner alone advances its two
cohort regions upon checked completion. This is a change to ownership and
lifecycle, not merely moving the same per-fsync operation earlier in time.

## Invariants

1. Binding only follows the existing registered ordinary full capture,
   exact native run/bitmap ownership and selected locator admission. Bind
   physical and wire coordinates to both full plan and ordinary scope;
   both coordinate spaces disjoint. The metadata engine is mounted only
   as an explicit lab opt-in, not a new general arbitrary-disk sink.
2. Legal state sequence `Clean → PendingDirty → Dirty → PendingTimes →
   Dirty ... → PendingClean → Clean`. Failure or impossible phase poisons
   the engine. A pending view has one owner and valid lifetime only under
   the existing mount write mutex; no page/folio/BH reference is retained.
   The phase choice cannot widen bound destinations. All predecessor and
   successor bytes are exact (including USA tags and replacement words).
3. All actual scope, old-byte comparison, plan bounds, witness exclusion,
   native mapping, coherent cache lock/error checks and postimage equality
   remain. No attempt to remove the existing first guard fence or change
   metadata/DATA order. The typed commit is called **only after** the same
   existing checked native completions, fence, exact successor readback and
   errseq check. It requires the same stable mount-owned expected wire
   allocation and both pending predecessor pages still exact, validates
   both disjoint destinations before changing either, then advances the two
   expected pages and state together. C retains a compatibility phase/dirty
   indicator for the old sink, not a second candidate producer.
4. Abort of any failed preparation, validation, existing DATA completion,
   metadata application, or flush poisons the pending view without
   advancing expected bytes. Existing terminal error latch dominates; no
   retry after mutation, no new fallback or automatic recovery. Actual
   media may have partial writes on EIO; ordinary dirty re-open still
   refuses. In-memory typed state is not a persistent commit record.
5. The previous fully decoded `prepare_pair` is an independent shadow for
   every DIRTY/TIMES/CLEAN transition. Its complete pair bytes and both
   coordinates must agree before the old checked sink may write. On
   mismatch fail closed. The ordinary full-scope/projection shadows also
   stay available. Independent whole-image oracle and native re-read are
   required even in nonshadowed timings. The shadow's large temporary
   workspaces are retained only when explicitly selected; nonshadowed
   typed mode discards temporary locator/candidate/stamp work after bind.

## Acceptance and measurement

First implement only the existing fixed-file, no-new-allocation, external
INDX fixture. Guard raw successor equivalence must be exhaustive over the
currently supported test geometries and fixup tag wrap, with the old decoded
producer as oracle. Independently test phase legality, terminal poison,
predecessor divergence and exact commit atomicity in pure state tests.
Then compare actual old/new candidates on clean mount+write+fsync+unmount,
changed clean reopen and another session; full independent raw image, exact
old full reference and native driver read-only bytes. Virtual FILE/INDX/
flush EIO checks must agree on refusal, latch, actual allowed raw postimage,
zero acknowledgments and no typed publication after failure. Measure both
existing separate/grouped fsync workloads against the unchanged compiled
wave control and stock with counterbalanced identical tests. Report retained
metadata-proof/workspace allocations (requested bytes, not total mount RAM)
and guard/prepare timings. If wall time remains dominated by session guard,
transport or checked fence, don't advertise a throughput gain.
