# Journal-wide metadata ownership invariant

The prototype's custom undo log is **not the native NTFS log**. CRC-consistent
old and new block images and operation-specific verification alone do not prove
that a physical MFT or bitmap block belongs exclusively to the intended NTFS
attribute. A malformed unrelated DATA attribute could own the same cluster.

Journal initialization now proves metadata ownership **before initializing
the log**. A clean journal mount is not exposed until this proof passes.
Pending metadata recovery first reconstructs the exact allowed operation using
its old/new payload and plan; it then independently scans the original volume
view (logged OLD MFT and bitmap blocks overlay the live volume) before ANY
restore write. After recovery the clean metadata state is rechecked. This
must cover every metadata journal kind; ordinary data recovery has its
separate verified exclusive DATA mapping.

* Match MFT's on-disk unnamed DATA mapping exactly to the mounted geometry
  and to the MFT mapping; no sparse or overlapping metadata runs.
* Validate the MFT allocation bitmap (resident or allocated) and volume
  allocation bitmap, exact byte bounds and initialization, all metadata
  clusters reserved in the volume bitmap, and actual in-use bit agreement
  for every initialized MFT record.
* Scan every active ordinary, system and named attribute by bounded checked
  streaming mapping pairs. No other owner may overlap any MFT DATA run,
  MFT bitmap range, or volume bitmap range. No attribute lists/extensions
  in this experimental writable path (already explicitly refused for
  ordinary journal data ownership).
* Read-only mount behavior unchanged. The mount audit has bounded metadata
  cluster work, MAX_RUNS and MAX_RECORDS limits; unsupported layouts fail
  rather than weakening the proof. Exclusive block-device ownership remains
  required; external mutation of a mounted image is unsupported.

## Evidence

59/59 native host parser tests, including 8,000 deterministic malformed
mapping-pair comparisons against the checked parser, old-image overlay
bounds and a real mkntfs MFT mutation. No undefined panic symbols. Guest RO
baseline passed with all image hashes unchanged.

Actual QEMU 7.3.8 audit suite: 17 malicious cloned images (three crosslinks
in each of pre-init/clean/pending states; three clear allocated metadata
bits plus one active-MFT-bit mismatch in each pre-init/clean state) refused
with exact whole-image SHA including journal. A real generic CREATE(kind3)
write failure at ordinal 8, valid PREPARED state, engineered torn FILE record
and new allocation bitmap: recovered normalized **entire** volume exact.
No driver was loaded on the host. One initial stock guest scheduler int3
happened before PID1/module load, not a driver failure; retained diagnostic,
fresh full matrix passed. Harness retries only that explicitly detected
unloaded-module boot fault, with exact image hash, at most once.

Full actual GENERIC create 10 write ordinals, native remount, interrupted
recovery and old/new classifier passed with new audit enabled. Allocation
and multilevel index regressions run separately.
