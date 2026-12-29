# Checked metadata reference lifecycle, deferred design

This feasibility gate is **not an implementation or tested alternative**.
The parent stage's actual physical checked predecessor/successor checks,
native projection, ordinary scope, source mutation rules, checked
fences, error semantics and independent exact shadows remain the only
admitted runtime behavior. Preserve all. A candidate would change only
lifetime of two selected ordinary TIMES metadata objects, after the
existing DATA completion, in the same fixed-file synthetic admission.
No real-device activation, changed authority, DATA implementation,
scope waiver, dirty recovery, new journal format, concurrent raw writers
or general write support.

## Invariants and smallest eventual slice

1. **Identity and bounded ownership.** One local two-slot transaction
   inside `direct_apply(DIRECT_TIMES)` holds same mounted sb, phase,
   admitted exact physical+wire coordinates and nonaliasing expected
   predecessor/successor for both slots, bound to outstanding private
   expected-state lease in owner mode. Distinct physical/wire groups,
   distinct actual folio and BH, same exact selected FILE/INDX logical
   identity/USA schema. Each slot one positive BH ref and explicit folio
   ref. No unbounded persistent pin table, object lifetime across calls
   or Rust FFI, or editable page pointer retained outside its lock.
   Preserve all original bounds, projection/owner and independent plan
   checks. Physical/expected relation not inferred from prior unlock.
2. **State transition.** Acquire both refs using existing verified
   current reader. Compare both complete actual predecessors under
   each pair of locks before proceeding. No mutating operation here.
   Then proven wave path and sorted nonblocking folio/BH lock protocol;
   revalidate current mapping, index, folio size, attached single BH,
   device/block, clean/uptodate/writeback/error states, complete actual
   predecessor for both before modifying either. Build descriptors
   before locking as before. No change to allocation flags,
   submission/order/completion/status. Reference retention is **not**
   a substitute for revalidation.
3. **Transport pending.** Existing locks and wave join unchanged within
   actual apply. Retain refs (not locks) after both completions join,
   full success comparisons, and error check. No new reference survives
   across DATA, unrelated objects, another transaction or unmount.
   Do not repurpose completion pointers, hand-clear dirty/writeback or
   publish successor ahead of real completion. Keep original mounted
   writeback errseq cursor; check errors before, after I/O and after fence.
4. **Fence, observe, retire, publish.** After releasing apply locks,
   perform exact existing checked fence. Reacquire each slot's locks
   on referenced object; revalidate all mapping/BH identity/clean/error
   conditions afresh; compare complete actual successor. Do not accept
   invalidated, unmapped, stale or modified mapping from a pin alone,
   nor infer equality from expected bytes. After both actual checks
   and original errseq succeed, release refs and clear local views
   before private expected owner publication. Retain verified outstanding
   private token/view for existing publication. Separate DIRTY/CLEAN
   unchanged.
5. **Failure** at any comparison, identity, status, fence, errseq, guard,
   shadow or publication uses terminal semantics: abort/poison and
   retire refs and private token exactly once (after joined I/O where
   applicable). Never re-enter another write path after touching pages.
   On original pre-mutation contention only, drop all refs and use
   unchanged validated fallback including current checks. No stale
   mapping retries to hide mismatch/error. Cache eviction independent
   after transaction close. Existing sole-writer synthetic admission
   stays explicit, not actual-media exclusivity.

This would reduce duplicate actual lookup/scratch copy while keeping
eight complete actual before/after comparisons per TIMES. Initial
owner/census and actual scope, separate guard transport, existing DATA
completion/parser authority unchanged. No persistent ref across scope.
Actual comparison means coherent current native bytes under documented
kernel cache contract, not independent durable-media reads.

## Acceptance gate if a future workload justifies implementation

* Independently selectable, not-default opt-in TIMES candidate, same
  module with fastest old compiled-wave and #93 controls. Either
  successful path must meet actual pre/post exact-lock protocol, current
  scope/projection, old and new compare result equality with full bytes.
  Full old separate current read/lookup shadow before mutation and
  after fence, not pointer identity or a second saved expected view.
  Fresh lookups may use same actual coherent folio; label independent
  procedure, not independent physical media. Existing full independent
  copy cohort/Rust decoded shadow must pass, plus raw complete image oracle.
* Synthetic tests for zero/duplicate refs, mismatched mapping identity/
  coordinates/state, pre-mutation contention, error retirement once,
  no pending lifetime after success/failure, no post-mutation fallback.
  Repeated changed clean reopens, actual cache-eviction stress between
  epochs, full sparse/dense warm/cold verification. No stale pointer
  persistence or inflated cache/RSS claim.
* Preserve actual existing virtual FILE/INDX and final shared flush error
  tests; separate unchanged opening/closing guard error controls and
  full allowed raw postimages. Reopen dirty/mismatch refusals are not
  successful recovery; note original observed close-flush failure
  semantics (previous acknowledged fsync, no new clean ACK). No new
  DATA transport or failure-injection scheme. Only previously admitted
  synthetic fixtures and ordinary mount entry point.
* Quantify actual lookup count/copy bytes and relevant phase timing
  with independently checkable counters. Repeat matched g1/g4 sparse/
  dense old, copy, owner, optional pin and stock comparisons in balanced
  order, full oracle, unshadowed timing, immutable source hashes and
  physical traces. Show paired performance beyond TCG variation with
  unchanged sectors/fences/order and all comparisons. If not materially
  improving the workload, keep opt-in or reject. Budget indicates
  **do not implement this isolated slice for speed now**.

A broader reference-owning decoded native object layer might support
additional native metadata operations without cached raw aliases
and redecoding: correctness/operations work first. Arbitrary namespace
and allocation mutation, native restart/recovery, eventual actual-media
qualification require separate designs and proofs. This proposed
lifetime is neither a durability shortcut nor full/general NTFS support.
