# Larger bounded S windows, with native SI

This is an isolated source experiment derived from #46, not a production
module. Default staging remains 256 pages (1 MiB). For a registered synthetic
fixture with a larger already allocated reserve, explicitly permitting up
to 2048 pages (8 MiB) can reduce the number of DATA/metadata publications
for a large contiguous dirty range. Existing actual native origin validators,
relative ownership grammar, canonical runlist and extent limits,
checksums, DATA-before-decision ordering, and final clean drain are retained.
The new bound is enforced independently on the registered shape, decoded
native FILEs, Rust geometry, and C staged capacity. Actual physical
reservation increases from 1 to 8 MiB, and the per-mount staging allocation
can grow correspondingly. That disk/working-memory cost is not free.

The effect is on large contiguous fsync boundaries; many small fsyncs do not
magically combine. It does not change semantics of an unsupported extent
shape or offer an atomic whole-large-fsync promise. No interrupted-write
test, real device, host mount or deployment is included.

Proposed comparison: same fragmented 16-MiB target and same preallocated
8-MiB reserve; 128 x 128 KiB buffered writes and a single fsync. Compare
same S binary with 1-MiB vs 8-MiB staging, generic F with native SI, and
stock ntfs3. All initial user DATA, LCNs and SI will be matched; only F's
private arena enrollment requires its usual distinct setup outside timing.
