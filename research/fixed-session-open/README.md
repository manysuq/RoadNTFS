# A fixed-HOME guard lease that uses only existing v6 states

Scope: compile-time QEMU fixture on a new regular NTFS image; the original v6 selector, full OLD/NEW records, per-call stable ACTIVE, complete byte-verified HOME, fixed native-owner proof and stable FIX_CLEAN all remain. This is not a new disk format: a terminal FIX_CLEAN alongside two exact native Dirty guard blocks is already possible in v6 between the terminal marker and the final native flag clear. We lengthen only that interval across adjacent F requests.

* A warm lease records the exact terminal sequence only **after** both terminal copies are published. Before using it again, re-read/select the disk decision, validate owner/layout/epoch/contents with the standard path, require exactly that sequence and epoch and check **both** native guard groups byte-for-byte against the canonical Dirty image. No reliance on a cached dirty bit alone.
* F→F need not clear both guard blocks and immediately rewrite both dirty, so it avoids two native guard flushes per adjacent pair. The *selector* guards and all individual DATA/HOME commits remain.
* Before S, close the lease under the volume mutex and restore the original clean precondition. During clean unmount, after the normal drain, select and validate the latest on-disk terminal/owner view and restore both native clean blocks; a failed check does not declare the image clean. Cold handling is v6's unmodified terminal path. In the pathological case in which final clearing itself fails, do not claim clean native handoff.
* No independent external writable mount or shared ownership. No power-loss qualification or generic deployment claim. Holding Dirty longer changes the window in which an uncleanly detached image would require the experiment's native-flag reconciliation before native handoff.

Normal Linux guest test: two buffered S transactions and four fixed F. The old guard was reused at selected seq 6 and 9; explicitly cleared before the next buffered publication at seq 12 and on successful final unmount at seq 18. Retained fd and refault reads, clean cold RoadNTFS, stock ntfs3 full target/reserve and native bitmap/bystanders all passed. Primary digest prefix f3195c2b0bafdb03.

Run `python3 research/fixed-session-open/fixed_session.py` for the six mixed commits. `paired.py` compares F with guard held vs immediate cleanup inside one module and stock ntfs3 using the same 64×16 KiB guest workload and complete final unmount. Counters without completed matched runs are not performance evidence.


### Three matched positive timing triples

64×16 KiB, full fsyncs and native-clean unmount, 1 MiB user data. All three groups had the same counters: F immediate clear **5888 KiB/576 flushes**, guard held **4880 KiB/450 flushes**, stock **1536 KiB/65 flushes**. Exactly 126 guard flushes and 1008 KiB were removed. Median paired retained/original time **0.906×** (0.852, 1.294, 0.906), so one run **was slower**; do not present this as a guaranteed time speedup. Median retained/ntfs3 **4.91×** (4.91, 4.02, 5.49). The held path still does substantial WAL I/O and many durability boundaries. [Raw ordinary run data](paired-results.json).
