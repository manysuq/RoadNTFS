# Minimal missing native terminal/restart reference

A lawful independently generated, isolated regular-file native NTFS
lineage with 512B sectors, **4KiB clusters / 1KiB FILE** and qualified
log version/client geometry is necessary. A modern Windows version
may use another LFS version; do not silently substitute v2 for v1.1 or
infer matching producer from it. The #79 licensing/acquisition gate
remains; no registration or trial acquisition performed. Existing
sample is valuable but only an already-final static different geometry
snapshot, no producer ordering. Prefer an authoritative producer
durability specification if available; independently check complete
target-profile native bytes in addition.

Pin exact initial baseline and same single SI-only fixed-size timestamp
operation (no unrelated file/volume allocation/namespace changes).
Read actual MFT native mapping, open attribute target slot and client
epoch, complete RSTR copies, both dedicated tails and circular pages,
full reachable checkpoint/open/dirty/transaction tables, volume
primary/mirror, FILE record bytes/LSN/USA/USN and logical values. Need
these correlated observations from ONE native lineage, not unrelated
sanitized re-encoded examples:

1. Valid initialized baseline and an ordinary client-open checkpoint
   with complete current/oldest/start/client references and retained
   native history. Why the actual writer may use each next log location.
2. Actual ordinary proposed SI redo/undo action before terminal, with
   complete previous/undo chain, transaction instance, slot/epoch,
   reachable through still-valid root + verified contiguous page/tail
   publication. Which writes are already completed and durably fenced?
   Home still OLD or exactly documented other phase. Distinguish a
   native pre-commit undo obligation from a clean closed checkpoint.
3. Actual **durable terminal decision** for that very SI transaction
   (native Commit if it exists, native direct Forget if that is the
   true decision, or the real intermediate native mechanism if Forget
   is later cleanup). Capture raw action, terminal, complete transaction
   and dirty/open dependencies and actual same-home bytes, correlated
   to documented durable write/flush order. Need a state after the
   checkpoint where analysis observes the SI and terminal and complete
   native replica/forward reachability, including a tail candidate
   extending an older durable RSTR if proposing to avoid per-op root
   writes. A later closed/log-clean state with new home is insufficient.
   Most informative missing state: **stable native decision with home
   still OLD**. If producer does not allow that state, prove actual
   lawful intra-transaction update/commit/undo ordering instead.
4. Same exact home updated + native update LSN/USA/mirror/USN
   obligations, appropriate checkpoint retaining dirty/restart needs,
   later safe retirement and clean-close states. If native producer
   needs another decision/Forget/restart phase here, preserve it;
   don't call it redundant merely because Linux reader later frees slot.

Ordinary native producer snapshots alone do not prove crash atomicity.
Correlate with independently verified ordered producer contract (or
controlled native test evidence under separate approval). Later
qualification would require independent read-only graph/operation
validation and explicit outcome reference for "action reachable but
undecided" vs "complete terminal plus redoable old home", plus any
compensation/undo restart states and repeated interrupted recovery.
No such test performed here, no replay of public static sample. Actual
512B sector atomicity is not assured by USA. Need proof how torn/
invalid FILE and unknown bystanders are reconstructed from durable
evidence at restart; #95 assumes trusted old whole-group bytes in
memory and does not establish that for real media or native foreign
old/new home. Preserve exact checks and terminal error behavior.

Only after these prerequisites can #95's abstract terminal token be
replaced by a real native-derived decision and its model cuts become
native meaningful. A durable single log-phase combining SI action +
terminal may be desirable, but only if independently proven complete
intent whenever terminal is reachable and previous root dependencies
are retained through every allowed cut. Avoid per-operation RSTR
churn only if genuine native reachable page/tail protocol proves
forward history independent of that rewrite. The current reader
source and old sample show why these ideas are possible to research,
not authority to implement them. Never remove the checked home/DATA
acknowledgement boundary for speed. No runtime change or physical/
hardware qualification here.
