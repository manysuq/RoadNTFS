# RoadNTFS large single-active streaming writeback arena (model only)

Independent reference for a 16MiB-bounded **durable WB epoch**, distinct
format from packed and bank. Not kernel code or real disk testing. Ordinary
pagecache acceptance is outside this model; durable success is only after
the second ordered stable edge. Native ntfs3 dirty-private recovery and
hardware power-cut performance are not claimed.

Geometry: 4116 private contiguous 4KiB blocks (two alternating minimal
independent selectors, 18 reserved descriptor pages, 4096 DATA blocks).
Max128 original logical members, each at most32 exact complete physical
postimages; 4096 data pages =16MiB. Exact metadata size formula
ceil((128 + 40*members + 16*data)/4096), max18 pages; write used descriptor
pages only, canonical padding, fixed DATA offset. Separate selector binds
rich descriptor fingerprint, exact gen/slot/volume/anchor/count/layout,
not inline plan/CRC. Full descriptor validates original owner/MFT
generation/logical ranges against fixed trusted native mapping, distinct
physical target, all postimage CRCs and exact offsets. This abstract
Authority is not actual NTFS mapping proof.

CLEAN gen even / ACTIVE gen odd after initial gen1+gen2 clean pair,
adjacent monotonic selector witnesses. One active epoch and at most one
separate staged capture (~16MiB each + bounded rich descriptors), no
unbounded queued/staged data. Before copying new capture, check every
original range and alias/capacity/generation bound; exact edge partial RMW
from latest visible durable overlay/HOME. Capture owns immutable postimage
copies, not caller pointers; stage never appears in durable overlay until
commit ACK. No second capture while stage occupied. If prior active,
capture in separate memory is allowed but commit returns NeedDrain BEFORE
any new arena write. Prior active HOME all checked -> FF, alternate CLEAN
selector -> FF; only now overwrite arena. Staged data remains valid after
old HOME exactly materializes prior visible bytes and maps remain fixed.
Any attempted drain/append EIO latches and refuses subsequent use, no
silent split/retry; reserve generations for retirement and commit
before capture. New descriptor+DATA completion->FF, independent ACTIVE
selector->FF, only then publish/ack both logical members and active data.
Actual kernel workspace/locks/folio lifetime not implemented here.

Warm open strictly validates selected rich metadata and DATA before any
HOME and always successfully stabilizes chosen selector before HOME or
reuse—even if selected CLEAN. Model shows two distinct counterexamples:
cache-visible active with durable clean, unguarded partial HOME leaves
silent mixed HOME after cold clean reopen; cache-visible clean with durable
active, unguarded new arena reuse destroys required prior log. Guard
makes selected state stable first or refuses no further work. Selected
valid selector + bad/missing rich descriptor or data refuses; stale active
descriptor/data behind selected clean are not required. Newest selector
itself ordinary torn-terminal ambiguity remains as prior strict redo; no
arbitrary witness-loss or CRC collision protection claim.

Final clean native handoff writes only fully checked active HOME bytes
then FF and alternate clean selector FF. No arena reuse before successful
clean publication. Cold retries always also drain HOME exactly; later
native external write after clean is not replayed over by stale arena.
Initial explicit zero-anchor format two clean selectors, incomplete
initial pair refused.

## Verified pure reference

7 release tests PASS; fmt and clippy -D warnings clean.
* 2650 arbitrary independent header+three DATA/selector persistence cuts
  through ten arena reuses, cold native-equivalent exact HOME checked
  against independent byte oracle of original logical writes.
* 73 HOME/clean recuts and exact later clean native external write.
* Separate staged capture while prior active, immutable caller copy,
  Busy/NeedDrain no I/O, failed old HOME latches staged request, exact
  multi-owner partial RMW and preserved raw EOF slack.
* Selected header/DATA corruption/read EIO and resealed wrong mapping
  refusal, stale header/DATA ignored only behind selected CLEAN.
* Warm active mixed-HOME counterexample and warm clean reuse
  counterexample, guard fails before/after durability and no unsafe work.
* Exact actual max-model 128×32 pages =4096 postimages,18 descriptor
  pages, every selected last descriptor/DATA EIO required; full drain
  exact raw original caller bytes. No model wall-clock inference.

16MiB distinct write plus final clean: **8212 written blocks =65696
512-byte sectors, four FF** (18 descriptor+4096 data+1 active selector,
4096 HOME+1 clean selector). Prior actual wide/max same logical workload
used 16 epochs,64 FF,66048 sectors. Native ordinary fenced path measured
~32784 sectors/2 FF, weaker in-place DATA exposure semantics. This is
a real structural reduction in durability edges, not native parity:
still two DATA copies, four edges and kernel submission/CRC costs.
Actual kernel, larger reserved native fixture, independent QEMU fault
and matched benchmark require separate proof.
