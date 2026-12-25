# Combined branch integration: bounded allocation and retained resize

Independent branch alloc-integrate, exact combined base
`3945b3e725136ee5aeeaa83ea85609aa81ad8252` (index-integrate);
source independently verified commits a73c333 (kind19), 7afc117
(kind20), 3ceb47d (kind21), from dedicated alloc-prototype. Main repository
not modified or published. Original standalone design/results:
[GROW_TWO.md](GROW_TWO.md), [MAPPED_RESIZE.md](MAPPED_RESIZE.md),
[GROW_MANY.md](GROW_MANY.md).

New kinds preserve existing combined namespace/index kinds 5–16, their
native index leaf hierarchy handling and optional batched metadata log/
target submission. All new ordered transactions keep serial physical
live writes across required initialized-data, reservation and mapping
barriers; the existing batched payload mode is retained and independently
model-tested for those kinds including interrupted writes. New production
callers currently use one-block legacy scratch (no silently altered
write ordinals). Recovery work area 64 KiB, within explicit cap, no increase
to journal slot limit. Independent recovery functions marked no-inline to
avoid expanding the already wide combined dispatcher stack.

Combined CachedFile dynamic ABI differs from standalone fixed inline
FileMapping. New postcommit helper validates the initialized old cache's
exact bounded logical physical prefix, verifies freshly reread new
mapping, capacity, physical data/initialized length and flags, then
writes the existing 32-run allocated tail and opaque header in place.
No postcommit allocation and no stale inline state. Both inode and mount
writer locks held, caller invalidates file pages before commit and
publishes exact i_size/i_blocks after successful refresh. Old cache
mapping length is explicit (N for retained resize, N→N+1 for allocation).

The combined kernel module builds. 67/67 combined host parser/model
tests pass, including batched payload ordering simulation for new
kind19/20/21 across all modeled cut points and all unchanged prior model
tests. Fresh actual merged QEMU 7.3.8 test suites for kinds19,20,21 all
pass: adjacent/forward/backward signed physical mapping, retained
2/3/4-cluster resize and concurrent append, actual 7/8-block allocation,
all original write-stage failures and boundary faults, corrupt image/log
refusals, exact whole-volume rollback/finalization, native stock ntfs3
and independent raw/ntfscat/bitmap verification. This integration is
still experimental and RO default; actual native in-guest remount only,
not real host disks or Windows certification.

Results:
- [results/integration-model-tests.txt](results/integration-model-tests.txt)
- [results/integration-two-checks.txt](results/integration-two-checks.txt)
- [results/integration-mapped-checks.txt](results/integration-mapped-checks.txt)
- [results/integration-many-checks.txt](results/integration-many-checks.txt)

Separate unchanged prior indexed namespace and batched-resident actual
regression complete: deep/create/resize/name and resident batch all PASS.
One first index-name guest boot panicked in stock clocksource code before
module load; the complete retry passed all original write ordinals and
exact native recovery. See `results/integration-prior-regression.txt`.
