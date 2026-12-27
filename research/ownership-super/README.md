# Coalescing lazy native checkpoints while fsync still publishes each range

Separate **incompatible S-only synthetic-kernel fixture**, stacked on the
session experiment. No production source, user volumes, allocation, mixed
in-place writes, generic namespaces or general failure qualification. The
absolute ceiling is 32 acknowledged epochs without a checkpoint; the
previous native writer is serialized by the same mount-wide mutex.

An S operation has three different authorities. H opens/closes exclusive
native access. D selects a complete logical map, records the previous
logical decision, the actual settled checkpoint identity and the independent
content checksums. C identifies the last fenced and verified native HOME.
H, D and C are different replicated records with independent alternating
banks. C advances by its **own** serial rather than epoch parity because a
checkpoint can jump e.g. from native epoch zero to native epoch sixteen.

Before fsync, a fresh immutable capture writes only changed 4 KiB pages to
the complement of the *currently selected logical map*, not the last native
mapping. After DATA plus fence, publish the next full D + fence. A pinned
reader swaps to its new parser. Under the writer lock an older pending
checkpoint is either unstarted or already complete: only an unstarted one
can be superseded, and its buffers are released **after** the newer D is
durable. An already failed worker latches the write error; no reuse. While
a worker holds that lock no second writer can race partially completed HOME.

The real worker writes the selected MFT record groups and fences/readbacks
them. Then it publishes C and fences. A cold C equal to D must have an exact
matching native layout and decision identity. An older C must match the
exact base serial, epoch, mask and identity recorded in the latest D. Only
native old(C)/current(D) sector values are admissible during that transition.
Strict invalid-record refusal remains a limitation. At most one extra
replica repair is attempted on *known canonical selected* copies. No
claim is made here that a CRC is cryptographic authentication or that
arbitrary device faults are handled.

The full-file content witness hashes the ordered table of 4,096 little-endian
per-page CRC32 values using CRC32. For each normal captured write the warm
candidate table changes at only its captured indices. The aggregate and
the usual delta checksum are part of D. Pointer/table publication follows
a durable D. Cold private mounts scan **all 16 MiB** of selected data to
rebuild and check this table. This is a material workload cost, not hidden
inside warm fsync timing. A C-map is not a retained payload snapshot when a
VCN flips more than once. Normal native access is allowed only after CLOSED.

Reproduce with the parent fixture's pinned lab environment:

    python3 research/ownership-super/super_gate.py build
    python3 research/ownership-super/test_super_wire.py
    python3 research/ownership-super/super_cycles.py
    python3 research/ownership-super/super_bench.py

The benchmark reports warmed individual fsync bursts including final close
and separately cold mount+file open and mount-to-drain duration plus I/O.
Never infer physical SSD performance from these QEMU/TCG regular images.
Observe actual SUPER_HOME and SUPER_SUPERSEDED counts on the guest before
claiming a checkpoint was saved.
