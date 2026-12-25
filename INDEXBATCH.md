# Experimental payload-only journal batching for allocated leaf create

Regular file creation in an already allocated I30 leaf uses journal kind10.
Its C caller already allocates the checked `(4+1)*4096` metadata workspace.
The Rust parser continues to use only the first 4 KiB for all preflight route,
MFT allocation, exact old ownership and mutation proofs. Once those proofs
succeed and the attempted flag is set, the full existing workspace captures
all four old blocks. `Journal::transact_metadata` then writes the old images
as one contiguous payload run and new images as another contiguous run, and
flushes both before it may publish PREPARED.

The journal format, count, block addresses, CRCs, state generations, recovery
logic and exact raw preflight do not change. Kind10 is explicitly excluded
from batched *live* target submission. The established live sequence remains:
PREPARED + flush, dirty marker + flush, target FILE, MFT allocation bitmap,
I30 leaf, final target flush, COMMITTED + flush, old dirty marker + flush,
CLEAN + flush. No dependency barrier removed. No batching opt-in for kind22
mkdir or any other indexed or metadata operation, including MFT init and
cross-parent directory move. Legacy one-block workspace still supported.

Real fault harness now discovers all observed virtual write-request ordinals,
not an assumed number of per-log-block requests. Before PREPARED, any old/new
payload completion subset is permitted, but every nonjournal target byte and
unused log tail must be unchanged. After PREPARED, the independent old/new
FILE/INDX/MFT allocation oracle verifies full payload CRCs and exact live
serial-prefix writes; recovery must produce complete old or committed new
normalized image. It also checks torn sector history, interrupted reverse
rollback, forged CRC-valid leaf routing, impossible live byte, malformed USA,
I30 bitmap and physical crosslink refusal, native remount and exact namespace.

Pure tests exercise every arbitrary 4-block completion mask with and without
tearing in either of the two payload-run submissions (64 failure cases), and
102 before/after/torn publication and serial live cuts. No failed payload may
publish a header or mutate the live target/dirty marker; successful payloads
must both be durable before PREPARED and live submission must remain serial.

Experimental only, synthetic VM images; no host filesystem mount/module load
or real disk. This is not native Windows $LogFile compatibility.
