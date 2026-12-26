# RoadNTFS generic hot-range double-bank selector v2 (pure reference)

Independent new protocol, not an actual kernel driver or real-disk test.
Ordinary arbitrary/torn/reordered persistence between completed FFs,
same strict valid-witness corruption semantics as full-DATA redo.

One exact fixed owner/sequence/aligned 128KiB range. Two 128KiB private
banks, two independent rich descriptor blocks, and two independently
sealed 4KiB selectors; no append ring, intermediate tail, or background
HOME copy. Write complete postimages and rich exact
volume/anchor/owner/sequence/logical range/physical plan + all 32 CRCs
to the inactive bank and descriptor, stable payload FF; write alternate
minimal selector with monotonically adjacent gen/slot parity and
independent descriptor fingerprint, stable FF; ACK and only now reuse
old bank. Generic device needs no
power-fail multi-block atomic guarantee. A torn/unpersisted alternate
selector selects previous valid generation. Read EIO or any valid sealed
selector with wrong format/range/identity fails closed. Valid selected
selector with corrupt rich descriptor or DATA fails closed: NEVER
silently use older bank.
Older valid selector may legally point at inactive bank being overwritten
or torn; its descriptor/payload are not required, never validate/replay them as latest.
The same unavoidable loss/corruption ambiguity of newest marker itself
as existing sealed-marker redo is explicitly retained, not arbitrary
bitrot protection. True 512B atomic hardware could additionally rule out
ordinary torn marker, but not assumed in this generic mode.

Warm reopen after ambiguous final marker FF must validate selected DATA
then successfully stabilize the selected selector before reuse even when
selected clean. Concrete counterexample without guard: visible new bank
selector, durable old; reusing durable old bank tears prior ACK on cold
crash. Model tests this exact failure and guarded recovery.

Current live overlay is selected full DATA; partial RMW within same bound
range derives complete new postimages, keeps exact untouched edges.
Different owner/sequence/range refusal occurs before I/O, no mixed live
formats. Initial actual prototype can bind only one full 128KiB file and
refuse other writes, then optionally support checked partial within it.
Final native handoff: validate selected bank, ordinary full HOME writes
and stable FF, only then alternate clean selector and FF. On incomplete
HOME, mandatory selected bank retained and exact replay; after durable
clean, later native DATA is not overwritten by old stale bank. No general
native automatic recovery without private driver, no metadata mutation.

Pure model 7/7 PASS, 2650 ordinary repeated descriptor+data/selector cuts, 73 final
HOME/clean recuts, all32 active postimage corruption refusals, read EIO,
valid sealed wrong owner/physical plan, stale-bank corruption ignored,
partial RMW, disjoint/owner error before I/O, generation overflow, explicit
init, warm guard and reused bank. Same default contract, no claims of
atomic hardware or one barrier. 16x128KiB + final HOME/clean: 4616 sectors,
34 stable edges (32 commit + 2 native drain), compared to matched v1
~5144 sectors/38 FF and shadow v2 ~4640/37. Exact model counts, not elapsed
time. Current hardware native FUA=1 makes conditional small selector FUA
meaningful, but default QEMU emulates and this model does not benchmark it.

## Corrected strict v2 format (supersedes initial model)

The first version embedded rich mapping/postimage CRC fields in the
selector seal. That weakened independent descriptor corruption evidence:
a damaged selected descriptor could look like a torn selector. It was
**never loaded or accepted as equivalent**. Version 2 uses separate
immutable descriptor per bank, durable alongside DATA before a separate
minimal selector publication. Valid selected selector plus corrupt
descriptor (including recomputed descriptor-local CRC) or DATA refuses
recovery. Stale descriptor/data are intentionally not required. New
tests enumerate arbitrary independent four-way descriptor+three DATA
persistence choices through 10 bank reuses (2,650 cuts total), plus 73
HOME/clean recuts. 16×128KiB and final clean: **4616 sectors, 34 durable
edges**, not the earlier inline count. No hardware throughput claim.
