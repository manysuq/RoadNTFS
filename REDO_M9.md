# M8a direct newest checkpoint + M9 ordinary borrowed input/workspace

M8 merge exact CRC validation still covers every complete prefix record.
If newest full plan covers every older physical target, use that existing
immutable snapshot postimage slice and exact source order directly in one
verified write_blocks completion (C lock sorting unchanged); no redundant
sort/pack. Same home flush and exact serialized durable prefix tail.
Omitted/whole skipped counters only retired after durable tail. Otherwise
existing M8 sorted final-postimage merge. New model unsorted [B,A] exact
source order with sentinel pack workspace unchanged.

Separate async-only experimental_redo_borrow_input mount modifier, no
live change. Exact pos==aligned_pos and count==plan_len can borrow the
already captured owned immutable kernel input (individual copied user
iterator or synchronous group's owned combined capture), no redundant
per-write postimage allocation/copy. Borrow lifetime through synchronous
append only; append_cached still copies its own live durable postimages
before marker, never holds caller pointer after return. Partial-block
RMW still reconstructs complete original raw slack and newest overlay,
using separate initialized 128KiB per-mount work. Warm descriptor scratch
uses existing initialized redo scratch only under write_lock after any
unlocked ring wait; full-ring fallback may use same scratch before append,
which builds descriptor afresh. First ownership proof local scratch
unchanged. Explicit borrowed allocation ownership booleans prevent frees
on every exit. Snapshot/merge workspace remains separate. No changed
write mapping, buffer invalidation, payload/marker or home/tail order,
fsync/ACK semantics, or native handoff policy. No actual user pointer
borrow and no new persistent format.

Warning-free Kbuild; full 134 models passed / 2 historical ignored.
Normal module tmp/binaries/redo-m9-normal-verified.ko SHA256
6a953f1d3d2492b2060a259403fa9eb91632d7986c90f5b695fea1f2fcdf7cf3;
no test-only delay marker.

Actual QEMU REDO_BORROW_SUITE=PASS, tmp/redo-borrow-suite-67x97_r2,
tmp/redo-m9-suite.log. Real 16 aligned full borrowed inputs,25 unaligned
partial workspace writes,40 warmed scratch uses; final 17-byte write
at EOF preserves raw cluster slack, complete native/raw exact. Same-SB
borrow option mismatch rejected. Actual maximum 32-postimage O_DSYNC ACK
and fences before cut, raw home old and valid marker, exact native
recovery. Separate merged descriptor/payload WRITE EIO before marker,
no commit/home mutation, latch, exact old native recovery. Actual two
adjacent O_DSYNC callers share one 32-postimage marker, borrowed combined
owned input, both fences/overlay ACK then cut with raw home old and exact
native replay. No host install/mount or real device change.

M9 same-binary matched compare merge (direct-newest M8a) vs merge+borrow
vs native, hot/mixed, all explicit fences and full clean drain; distinguish
M8a always-on merge fast path from borrow flag and do not infer causal
performance from cross-session median differences.
