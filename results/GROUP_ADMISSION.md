# M1d — optional ordinary FIFO group admission

Independent std synthetic GroupWal over validated AsyncWal, unchanged
fixed-slot format and two durable phases per actual transaction. No
filesystem/kernel integration. Empty queue immediate caller commits,
no explicit rendezvous or delay. While busy, at most four admitted
prevalidated waiting full postimage bodies; caller-owned waiting
buffers outside this bound. Logical maximum images fixed; normalize
excess caller Vec capacity, reserve before admission. Active up to two
bodies, committed ring and worker memory separate. No claim bound on
arbitrary userspace caller thread count.

FIFO head may combine only immediate already waiting neighbor with
same owner/sequence and disjoint home indexes, combined ≤32 images.
No incompatible skipping, overlap or partial-write groups, no new
commit kind. One combined record/marker, both callers ACK exact same
sequence only after existing durable commit returns success. No queue
mutex across I/O and no split retry after attempted combined commit.
On terminal core failure queued callers notified, successful previous
ACK and published peer result never revised. Non-I/O generation/seq
Exhausted closes new wrapper admission, but underlying healthy fence
and clean finish for previously durable prefix can still succeed.
Not every wrapper terminal implies persistence failure. sync_ack and
drain apply to already committed prior work, not unlinearized queued
requests. Consuming finish after borrowed callers complete; no exposed
inner mutable writer bypass. Ordinary Error handling, not panic-safe
or actual kernel lock proof.

Local 20/20 release tests and clippy: real blocked-first-write handshake
gives first solo, two genuine outstanding compatible callers same seq;
FIFO incompatible/overlap control, invalid neighbor refused, max queue4;
two actual group failure cuts before payload and after durable marker,
both grouped callers EIO, no split retry, prior ACK retained, whole
unacked group possible only once durable marker exists, exact recovery.
Peer independent 3/3 tests also validate full queue + extra caller,
terminal wake all, ordinary group failure/no retry, FIFO and exact
whole home recovery. No claims of native ntfs3 speed from these tests.

Worker benchmark planned: 1/2/4 callers, same exact varied-byte full
postimage disjoint inputs; no artificial gathering, record actual group
counts without filtering. Entry-to-ACK latency includes mutex/queue,
end-to-end includes all final drain and worker join.
