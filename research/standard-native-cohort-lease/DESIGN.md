# Single owned expected cohort with a checked read lease

Stacked on #92's tested mount-bound typed ordinary metadata transaction. The
#92 owner held a private exact predecessor copy of two 4-KiB groups in its
transaction and a separate mutable expected native bundle in C. That was a
safe first ownership slice (retained proof/workspace 44,840 → 17,688 B); it
also introduced more recurring copying/checking and did not improve warm
speed. This stage targets the structural duplication, not the physical
checked write/fence path or a general NTFS mount.

## Ownership and lifetime

During the same initial independent native capture, a C-owned mutable
allocation is filled exactly as before. After all binding succeeds, an
optional Rust `OwnedMetaTxn` acquires that stable allocation's unique mutable
ownership and release right. `direct_state.live` becomes a `const u8 *` view
for every ordinary scope/projection/read comparator. Its only legacy mutable
alias is assigned in modes that did **not** transfer ownership. Owner-mode
mount failure before transfer is still freed by C; after transfer only the
Rust owner's once-consumable release returns the original allocation to
C's allocator cleanup. No page/folio/BH references retained.

The same mount write serializer excludes all other metadata transitions.
A typed state `Clean`/`Dirty` issues one nonzero monotonically numbered
lease, moves to `Pending(phase)`, and supplies the old physical transport
with a const successor pair plus the **two exact predecessor slices from
the owned allocation itself**, never a digest or sampled check. Both
predecessor pointers must be the exact bound wire coordinates. The C sink
retains its native bounds, witness exclusion, actual locked predecessor
comparisons, all completion/error checks and actual successor readback.
The lease views remain immutable until the sole owner ends the lease.
All C views and token are invalidated before the owner can mutate its wire
allocation. There is no ordinary concurrent mutator or mutable C alias in
this mode. The old copy path is unchanged for the control.

Only after the same required successful native DATA ordering, metadata
completion, checked flush, exact postimage and errseq can the C caller
present the unique phase+lease token for private expected-cohort publication.
The owner validates both disjoint exact bound coordinates and token before
writing either new group, advances state only for that one successful
publication. Any error or invalid token poisons the owner and drops the
view; it cannot reissue a lease. The old mount failure latch dominates.
No claim that Rust state proves disk durability or supplies journaling.

## Independent proof, not a generation-only shortcut

Full actual ordinary scope comparator, native full capture, owner mapping,
projection exclusion, original registration pin, and all old physical
pre/post/fence checks remain. No proof weakened by comparing a page pointer
or generation instead of actual bytes. The only omitted check is comparing
a borrowed immutable predecessor to a second copy of the **same expected
private cohort**; with no other mutable owner this is a tautology in normal
mode, and the old copy-based proof remains independently executable.

The explicit shadow mode allocates an entirely separate full expected bundle
from the already validated initial bytes, owns it in the unchanged #92
copy-based typed state machine, and runs its prepare/commit independently.
Compare the full expected bytes of both cohorts before preparing, before
any metadata application and after publication; compare both exact old copy
pages with the leased pages and both proposed successor pages/coordinates.
Also compare the original full decoded `prepare_pair` independent producer.
C never mutates the owned cohort directly. A shadow disagreement is terminal,
not a fallback. This deliberately expensive diagnostic copy is reported
separately and not enabled in the nonshadow path. Whole raw disk postimage
and independent native read checks are required in nonshadow runs too.

## Acceptance

Pure lease legality/poison/wrong-token/repeated-token tests plus exact
unchanged guard reseal tests. Same fixed-file supported native shape only.
Two changed clean sessions, full old copy + full decoded shadows on 64
separate and 16 grouped fsyncs, cache eviction, exact request order traces,
actual virtual metadata/guard/ordinary I/O completion failure tests. Compare
old compiled+wave (best validated speed path), #92 before-copy owner,
owned predecessor lease and stock ntfs3 using the same final module for
Road modes, same executable, same seeded regular images, rotating order,
full raw model and all arms retained. Record retained requested workspace
bytes separately from common cohort and shadow allocations, and compare
actual elapsed preparation and warm/drain. No speed promotion on noise or
weaker durability. No actual disk or host-kernel installation.
