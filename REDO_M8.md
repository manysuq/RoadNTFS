# M8 exact latest physical home image completion batches

New explicit experimental_redo_merge_checkpoint requires async redo,
overlapping snapshot, whole-record coalesce opt-in; no live option swap.
Snapshot has bounded 256-entry heap-owned final plan (complete Snapshot
≤8KiB, tested), separate initialized 128KiB pack workspace; no kernel stack
large array or alias with live cache, original snapshot cache immutable.
All complete committed records CRC checked before any home I/O, even
fully shadowed. Iterate prefix newest→oldest, choose one final postimage
per unique physical target with exact source offset, bounded insertion sort
by physical target, verify distinct sorted targets. Pack up to 32 blocks
from distinct records and submit existing verified array-of-target
completion batch, wait every submission. Distinct final home images
commute while original full durable log remains pending and replayable.
Same one home flush then exact serialized prefix tail write/flush; suffix
continues overlay, no log slot reuse before retirement. Replay unchanged.
On any failure retain original log, latch I/O. Counters omitted blocks,
completion batches only account after successful durable tail. Same
algorithm for background, synchronous full-ring fallback and clean drain.
Old M7/M5/undo/sync default options remain independent. No native $LogFile
or broad mutable-map/metadata support introduced.

Models 133 passed, 2 historical ignored (new latest partial/disjoint with
suffix, exact unique sorted batch, all18 home/tail ordinary cut cases,
256 distinct max plan, shadowed earlier CRC refusal before any I/O).
Warning-free Kbuild. Normal module tmp/binaries/redo-m8-normal-verified.ko
SHA256 6781ba85f5531975a16bcfc13451be451ce350228807effa90628c5bf896b6b4;
no test-only delay marker.

Actual QEMU REDO_MERGE_SUITE=PASS, repeated, 32-run ordinary file. 80
actual O_DSYNC ACKs, every fence/overlay read exact; 450 logical
postimages, omitted 90/69 (capture schedule dependent), 20 merged home
completion batches, complete independent native/raw exact. Actual
merged retired prefix four records, fifth durable ACK marker still
pending at abrupt cut, exact native recovery. Separate real home WRITE
EIO of four-record merged checkpoint at chosen physical sector after four
O_DSYNC ACKs; later fences/read/write latched. Peer independently checked
first fixture: one old faulted block, 31 exact final-latest home blocks,
zero intermediate/shadowed home values, all four original durable
markers/postimage CRC/physical plan intact, exact recovery/native and
entire unrelated raw unchanged. Options/active SB incompatible merge
modes refused. Initial fixture tmp/redo-merge-suite-dd4t45jn, final fixture
tmp/redo-merge-suite-m9w2wgyb, logs tmp/redo-m8-suite.log and
tmp/redo-m8-final-suite.log. No host install or real-device changes.

Matched performance separately uses exactly same normal 128KiB hot and
64 mixed ordinary calls from M7, same prepared seeds, actual strict
fsync+syncfs, final full clean drain; compare M7 overlap / M8 merge /
stock ntfs3. Pair comparison separately. Native ordinary in-place DATA
fsync is not the same full-DATA transaction crash contract.
