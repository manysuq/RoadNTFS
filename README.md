# Kernel-shaped streaming arena pure persistence core

Separate ordinary filesystem reliability research, no real devices or kernel
integration. The independently written peer reference is
`roadntfs-stream-arena-model` ef9295a (7/7 plus 2650 append cuts/73 recuts).
This implementation is independently kernel-shaped and allocation-free in
normal logic. Fixed 4116 blocks = 2 alternate selectors, 18 reserved rich
header blocks, 4096 DATA blocks. 128 members <=32 pages each, one inode and
canonical increasing rounded logical spans, arbitrary unique physical targets
must be independently re-proven by a trusted native file mapping at attach
and commit. Header uses only necessary pages, data starts at fixed block20.
Selector seal and exact independently persisted rich header CRC bind each
owner/sequence/range/target/full postimage CRC. Old format refused. CLEAN
selected gen2 then odd ACTIVE and even CLEAN, each adjacent alternate selector;
reserve next CLEAN generation before append. No reuse until all HOME and
CLEAN selector successfully flushed. Warm selected state revalidated and
flushed even CLEAN before any reuse or HOME replay. Unaccepted volatile page
cache data not represented by this durable core. Durable 16 MiB epoch is the
atomic replay unit; a larger stream or smaller background writeback units are
not one syscall-atomic transaction. Terminal selector torn-vs-later media
corruption ambiguity inherited, no arbitrary bitrot-proof claim; a valid
selected selector with corrupt descriptor or payload fails closed.

Pure test exact 5/5, 528 ordinary append cut states (64 complete unacked),
360 HOME retirement cuts and 361 recovery recuts. Every selected map
independently checked before replay. Both warm active and clean reuse guards,
selected header/data corruption, wrong trusted map, aliases, shape/generation
and no-fit guard. Max 4096 full postimages, 128 members, 18 header pages,
8212 written blocks/4 successful persistence edges including final HOME plus
clean, no timing claim. State 227496 bytes, independent stage and cache 16 MiB
each, attach recovery work 16 MiB transient. No concurrency in persistence
core; eventual C pagecache capture stage separate and mount serializer.
