# M10 equivalent durable private marker BIO PREFLUSH + FUA

Explicit async-only experimental_redo_marker_fua, no live mode switch;
4KiB PAGE_SIZE gate. No change to persistent marker format or ordering.
`Io::publish_redo_marker` default flush→write→flush, preserving old model,
synchronous redo and async default. Override only after successful full
payload completion. Linux block-layer PREFLUSH makes previously completed
payload writes durable BEFORE marker write; FUA makes marker durable
before successful completion (block layer emulates if needed). Two logical
persistence edges unchanged; not a single unordered flush/CRC scheme.
Reference: https://docs.kernel.org/block/writeback_cache_control.html .

C exact narrow marker BIO: successful Rust attach independently validates
anchor mapping and recovery then exports immutable base/volume/sequence;
C matches encoded marker magic/version/anchor identity/count and exact
checked private slot address, 4KiB alignment/bounds, RW/async/flag, writer
lock. Allocates separate immutable page+one exact-size BIO with
REQ_OP_WRITE|REQ_SYNC|REQ_PREFLUSH|REQ_FUA, map/copy/unmap before sleep.
Takes ref+lock of exact clean target buffer head, rejects dirty, invalidates
uptodate, does NOT mark dirty before PREFLUSH or at all. Successful
submit_bio_wait copies marker to coherent BH and sets uptodate; on error
leaves invalid, logs original marker completion EIO, original append
latches/no retry. All page/BIO/BH resources released; worker home addresses
proven distinct from reserved log. No live Rust &mut borrow from C callback.
No device feature changes, no host mount/device or production claim.

New contract model checks all18 payload-write/preflush/marker/postflush
ordinary cut cases, complete unacked marker admissible only after payload
durable. Full135 passed, historical2 ignored, warning-free Kbuild.
Normal verified module tmp/binaries/redo-m10-normal-verified.ko SHA256
b0600e098c63295eae11e5372dde41c033eca2afdcaf8bb8740c6d887633e714;
no test-only delay marker.

Actual QEMU REDO_FUA_SUITE=PASS, tmp/redo-fua-suite-y7ttgiib,
tmp/redo-m10-trace-suite2.log; independent peer 7/7 raw predicates/trace.
Guest reports queue write_cache=write back, fua=0: virtio blk-mq emulates
two durability phases, not native hardware FUA claim. Clean41 actual
durable marker BIOs, ring wrap, aligned+partial+EOF slack exact native/raw.
Actual max128KiB O_DSYNC ACK+fsync/syncfs before any home at abrupt cut,
raw old home and exact32 postimages/marker, native exact new recovery.
Actual adjacent two callers single exact FUA marker, both fences/overlay
succeeded before cut, raw old, independent native exact replay.

Four ordinary fault phases:
- Payload actual merged WRITE EIO before marker, no valid marker/home
  change, native old.
- Preflush blkdebug state arm after payload: guest trace payload264 sectors
  WRITE completion0, first FF issue and completion−5, NO marker WRITE
  issue; original marker BIO receives EIO, no valid marker, native old.
- Marker exact selected sector WRITE EIO, no valid marker, native old.
- Postflush: guest trace payload completion0, first FF completion0, actual
  marker WRITE issue+completion0, second FF completion−5; original marker
  BIO EIO, no syscall ACK, raw old home with valid complete unacked marker,
  native replay exact new. No partial accepted value.
All subsequent durability/read calls latch on error. Test tracefs ONLY
inside guest, not host, not used in performance. Early trace attempt
misclassified Linux original WRITE error (actually internal flush); later
serial printk split cut marker and timeout. Both preserved, corrected by
actual request issue/complete trace and repeat observation marker without
further I/O. Trace phase parser now independently checks exact ordering
from saved successful logs. QEMU test semantics reference:
https://www.qemu.org/docs/master/devel/testing/blkdebug.html . Actual
abrupt VM cuts/faults are not physical NVMe power-loss claim.

Matched performance runs normal module with flag absent/present, same
M8a merge fast path, no borrow flag (M9 no robust latency improvement),
hot/mixed ordinary O_DSYNC and each fsync+syncfs, exact clean drain, plus
adjacent pair comparison. Real queue FUA0, therefore measure rather than
expect a hardware flush shortcut. Separate radical generalized epoch WAL
and COW extent exchange model are under independent development; M10 does
not change native metadata or claim broader data/metadata support.
