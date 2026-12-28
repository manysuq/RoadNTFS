# One native S and fixed one-page DATA route

An isolated positive ordinary-operation experiment on #54, using the
explicit `RTJXGEN1` / `RTJXMD01/HD01/CK01` private registration/record
version. Earlier compact #34 already proved the principle of selected
S/F on a different fixed geometry and direct O_DSYNC route. This is
not two unrelated binaries, a second generic WAL behind an S digest,
or a claim to have ported all #49 generic F.

* One ordinary buffered inode writer and writeback iterator select
  either native S ownership exchange or **F1** retaining exactly one
  currently selected physical page. Actual native logical lengths and
  matched partial EOF rules come from #54. Existing mount-local parser,
  complete ownership/bitmap audit, native SI stamp and selected
  whole-target digest apply to both families.
* Reserve two OLD+NEW 8-KiB banks in existing private control pages
  12..15 (registration starts at 16). Chosen generation parity derives
  the bank, not an external LBA. The single canonical D descriptor
  adds family, logical first VCN, old CRC and aggregate OLD+NEW CRC;
  D.sum continues to bind the new payload. F1 preserves the geometry
  portion of the mask while validating the content timestamp rank.
* F1 first retires preceding pending S, verifies its exact current
  selected cached native allocated span, checks complete native OLD
  against the already selected page CRC, and composes complete NEW
  from the same immutable dirty-page source, including exact hidden
  EOF suffix. WAL OLD+NEW -> fence -> D -> fence -> native coherent
  DATA HOME -> fence -> both native FILE HOME records -> fence -> C
  -> fence, before the successful writeback/fsync. Native FILE USN
  still follows content epoch for both records; reserve visible
  timestamp is not changed. No second layout generation optimization.
* The bounded chooser `joint_policy=0` (default) retains ordinary S;
  1 permits F1 only on explicit relative-coordinate capacity or
  **future** native FILE encoding capacity; 2 preferentially chooses
  F1 for one-page windows, retaining S for all others. Existing native
  old FILE proof failure, invalid geometry, audit failure, ordinary
  I/O, nonzero unknown record slack or multi-page capacity failure
  is not a fallback. The capacity-only path distinguishes future
  ENOSPC from any current-layout inconsistency and reruns the same
  complete expected FILE proof; no F decision after failed publication.
* The new reader recognizes a **clean** selected F1 D, verifies the
  actual bank contents against D and the selected native DATA against
  NEW, and still recomputes the complete logical digest. A selected F1
  with unclosed H or lagging C is explicitly refused before any
  attempt to recover. This ordinary pilot has no interrupted-write
  qualification or relabelled production guarantees.

Preliminary verified result: case 0 (aligned 1537/47 pages, borrowed
source, policy 2) used one same buffered interface for three S and four
F publications, eight pwrite / six fsync across two writer mounts and
two no-edit cold reopens. Independent literal raw image oracle matched
all 128 MiB incl native FILEs, SI, guard, reserve, D/H/C and OLD+NEW
bank; native stock reader checked both complete files. Further positive
cases are being run. [Verified rows](ordinary.json).
