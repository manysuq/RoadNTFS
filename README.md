# RoadNTFS commit-epoch group design (synthetic protocol model)

Independent radical concurrent-write design. Not a kernel module, no real
filesystem or device I/O, and no claim of native write throughput. This models
only ordinary fixed-size uncompressed allocated logical ranges over a validated
synthetic owner-to-physical mapping. A production driver must independently
prove the actual NTFS mapping for every member, preserve immutable mapping
while this experimental mode is mounted, and bound/preallocate all work.

One durable group certificate at the first modulo slot binds ordered contiguous
sequence numbers, every exact member descriptor CRC (owner/generation,
logical range, complete physical postimages and checksum), count and volume
identity. All descriptors/payloads finish then one durable barrier, certificate
write, second durable barrier (equivalent proven PREFLUSH/FUA is possible).
A valid certificate permits whole group recovery; no individual member marker
or partial group ACK. A failed attempted write is terminal, no split fallback.
An unacknowledged fully persistent group may survive a cut; every acknowledged
group must survive. Prior group slots never reused until alternate durable tail
publication retires entire group boundaries. Capture immutable group prefixes,
write final latest home postimages and flush outside writer serialization, then
retire exact captured group identities under serializer while suffix may append.
Recovery validates **all** current-window certificates and all members before
any home write, rejects gaps/overlaps/later valid marker; errors are not empty.
An old stale marker from non-first slots is ignored only by absolute sequence.

Serial O_DSYNC cannot receive group amortization. Queue leaders must admit
owned kernel-copied inputs before locking, bounded by record and memory limits;
canonical inode locks then mount serializer, exact stable same-size mapping.
Earlier provisional group postimages participate in overlapping partial RMW;
complete group publication is the overlay visibility point. Multi-owner mapping
aliases are refused. Prohibit mutable metadata in initial version. Dedicated
new private log version/identity; never misread a legacy single-marker anchor.
A separate ordinary buffered POSIX mode would not promise durable ordinary
write return and must be measured separately from strict O_DSYNC.
