# Session-guarded range ownership: candidate, not qualified kernel code

The measured baseline's 2048× smaller DATA does not make fsync cheap. A 36 KiB
decision, two native dirty-guard writes, GUARD, ACTIVE, HOME, CLEAN, and native
guard clearing are expensive for 8 KiB. The compact wire removes duplicate MFT
images; it still has a per-operation guard cycle. This design changes the
ordering contract while preserving old-or-new recovery. Keep it a separate
experiment until normal, error, and recovery checks pass. No automatic fallback
to other on-volume journals; no physical hosts or user volumes.

## Two separate questions

1. **May a general native writer own this filesystem?** A session ledger owns
   the non-clean interval, records its base epoch, and is closed only after the
   latest native HOME is checkpointed. Only then may native flags go clean.
2. **Which of the two allocated twins owns each VCN now?** One current complete
   manifest holds the answer. It can remain the current authority after native
   HOME has caught up; a terminal CLEAN per transaction need not be necessary.

A future F (home overwrite) needs different payload-retention rules. Do not
reuse this argument for F merely by changing a tag: prove F→F, F→S, S→F, S→S
in the single integrated state machine. This candidate covers S→S only.

## Candidate sequence

* Under exclusive fixture ownership, preflight the input and protected union
  before first write. Admit only the fixed twin files, immutable candidate
  extents, pinned target incarnation, fully initialized ordinary DATA, and
  representable native mapping list. Fsync errors latch; unsupported inputs
  must not get an ACK.
* Publish replicated OPEN containing session ID and last closed manifest
  identity, fence. Set the two native dirty guards, fence and verify. No
  payload/decision until both dirty copies are stable. An interrupted clean
  to dirty transition must be distinguishable from ACTIVE-without-guard.
* Before lending any previous owner to the next transaction, require the
  previous selected **native HOME checkpoint and fence**. Earlier fsync may
  have returned under ACTIVE. The displaced payload can now be overwritten
  even while the old manifest remains selected: its target CRC covers the
  currently selected side, never the complementary twin. No production
  sidecar may claim an old full-file snapshot after scratch reuse.
* Write just captured pages to the complement of the selected mask, and fence.
  Fill a previously inactive manifest bank with a self-contained compact
  decision: session ID, generation, predecessor identity, anchored geometry,
  old/new masks, and CRC of selected DATA in increasing VCN order; use two
  replicas and a fence. Repair a singly surviving predecessor replica before
  reusing another bank. Return fsync success and publish the prepared parser
  only after this decision is stable. A new complete decision without a
  returned fsync may still win after an interruption.
* Finish native MFT HOME in the background, using exact old/new groups
  derived from the anchored seed; fence. No per-transaction CLEAN/guard-clear
  is needed for the next S→S exchange. The four HOME/reader/reuse invariants
  are unchanged. Any worker I/O failure latches the mount and must not let a
  later waiter report success.
* At clean unmount drain last HOME, fence, publish replicated CLOSED naming
  the final manifest/epoch and fence, **then** restore both native clean flags
  and fence. An interrupted clear is repaired only in proven CLOSED and with
  exact final HOME. A future opener starts a new session ID; stale manifests
  retained from prior sessions cannot be adopted solely because their epoch
  or CRC looks valid.

## Explicit requirements before implementation

* Define accepted combinations of session header, old/new manifest replicas,
  native guard sectors and native FILE sectors at every boundary. Unreconcilable
  observations fail closed before any repair. Treat first-ever seed and empty
  session close/reopen separately from a selected ACTIVE.
* Both target and complementary native file bytes, all bitmap bits, unrelated
  contents and recovery idempotence must be checked. Prior generation DATA
  must survive scratch writes not followed by a newer decision.
* Test two disjoint edits followed by an overlapping reversal, cold OPEN with
  all clean guards (open published, not yet armed), half-cleared native flags
  after CLOSED, repeat open/close at same layout epoch and delayed worker.
* Prove the remote mount never selects speculative DATA from an uncommitted
  new manifest, nor relies on a stale physical-address WAL. Unexpected
  external native modifications, compression, allocation, metadata edits and
  general cross-driver writer coexistence remain outside this fixture.
* Benchmark against real ntfs3 only with equal pwrite and flush contracts
  and final drain. Track actual emitted sectors/flushes plus elapsed time.
