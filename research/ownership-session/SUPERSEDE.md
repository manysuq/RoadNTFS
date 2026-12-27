# Next S-only candidate: supersede an unwritten checkpoint

Status: ordering model only. The session kernel prototype first fences a
native MFT checkpoint before every next S transaction. A later branch may
eliminate even that fence and MFT traffic while several durable fsyncs
arrive in the same hot burst. Do not remove the drain from the current kernel
writer without implementing the extra on-disk fields and reader rules.

Let H be the last durably completed, read-back native checkpoint. D is the
currently selected complete range ownership manifest. No native writes are
in flight while the writer holds the same mutex used by the HOME worker.
There are two possibilities: the worker finished and H=D, or it has not
started and the verified old HOME is still H. A worker I/O failure latches
the session, never hands it to the next writer. The next DATA target for
each changed VCN is the complement of D, not of H. Thus writing it never
changes D's current logical target or the previous fsync promise.

* Next decision must identify the actual settled checkpoint **H epoch and
  full H mask**; its current logical predecessor is separately D epoch, D
  mask and identity. These may now differ by more than one epoch. The new
  decision includes its whole next map and changed DATA witness. Never
  replay physical ranges derived from a stale predecessor.
* An unstarted pending worker belongs to D. Only after the new decision is
  durable may the pinned parser and pending worker target switch to the new
  generation. A failed next decision cannot release D's pending state as if
  it succeeded. The exclusive/native dirty guard remains held across all.
* Recovery admits only the native bytes of H and the latest selected HOME
  (or their admissible sector mixtures during that HOME operation). The
  old baseline's one-generation HOME check is insufficient. New obligations:
  validate H actually follows a retained, anchored chain at publication;
  scope the recoverable cursor across history longer than the two banks.
  An H-map that just happens to decode is not an authoritative checkpoint.
* A previously modified VCN may flip twice without any actual native
  checkpoint. It then maps back to H's *physical address*, but contains newer
  bytes. H is a layout witness, not a retained payload snapshot. Preserve
  current acknowledged target bytes; do not promise native readers access
  under OPEN or claim the spare is a previous logical snapshot.
* Bound unconsolidated epochs to protect recovery cost. If validating the full
  set of post-checkpoint DATA is required, parity of H and latest masks is not
  the touched set: two flips cancel a bit but not a content update. Qualify
  durable touched-set/per-page witnesses or a suitably bounded retained chain
  before using this as an integrity guarantee. Cold repair is idempotent.
* Distinguish cancellation/deferment of not-yet-started work from superseding
  a partially written HOME. The latter is not allowed in this design. A
  native concurrent writer or externally changed MFT is never silently
  admitted; regular preallocated fixture, serialized reads and inode pin.
* Only claim the saved HOME work when observed on the guest device. Best case
  for 16 fsyncs is 16 DATA + 16 decision + 1 HOME rather than 48 steady-state
  fences, plus session open/close; workloads with idle gaps can still run one
  HOME per fsync. No extension to in-place F, a physical device, allocation,
  namespaces, multi-inode updates or native external writers is implicit.

## Candidate concrete encoding (unimplemented)

Reserve two new alternating replicated banks for C, a native checkpoint cursor
binding epoch, current mask and exact manifest identity. A worker holding
the writer lock writes HOME and fences, then writes C and fences. If C == D,
cold native HOME must exactly equal D. If C < D, D must explicitly name the
exact C as its baseline; a cold verifier admits only C or D sector-by-sector.
A partially published newer cursor can only name a fully fenced HOME. A
subsequent writer may carry forward either the existing C or the newly
established D as checkpoint, but never invent another C. Limit the number of
uncheckpointed epochs. This extra worker-only cursor fence is a real cost:
at one final checkpoint, the proposed 16-epoch best case becomes **34**
fences (16 DATA + 16 decisions + 1 HOME + 1 cursor), plus session boundaries.
At idle or one fsync per session it may do *more* work than the simpler
prototype.

For complete selected payload validation on this fixed 16 MiB fixture, an
alternative to a growing delta list is 4,096 little-endian per-page CRC32
values in RAM and an aggregate integrity checksum over that table in each
manifest. Copy the old table into an unpublished scratch table, replace just
captured entries, checksum and publish; swap tables only after the decision
is durable. Cold mount recomputes from **all** selected target pages. This
trades a bounded 16 KiB warm table and O(file size) cold read for predictable
metadata I/O; it is not cryptographic authentication and does not scale
unchanged to an arbitrary volume. Preserve an explicit changed-page witness
as well. No host disk or foreign-volume access is required.
