# Capacity is a routing decision for eligible synchronous writes

The disabled-by-default single-inode research mode `unified_auto=1` serializes users of the admission decision, not its background writeback. An aligned 1–4 page O_DSYNC pwrite first settles previous dirty folios and file-specific writeback errors, outside the volume lock. It validates the existing logical generation, materializes **both** canonical current native FILE records, then attempts to encode both proposed new native FILE records after transferring the incoming VCNs. This checks encoded deltas, native attribute bounds, preserved tail data, real FILE room and the driver's run-count limit.

* Candidate fits: the normal buffered S writer still proofs, commits and fsyncs it.
* Only the candidate returns EOPNOTSUPP: choose F before the new iterator is consumed or any of its new bytes enter the pagecache. F still drains pending S and proves both actual native mappings and physical ownership independently. A different family is never permission to trust a candidate physical address.
* Earlier write errors, unrepresentable **current** state, owner mismatch and unexpected errors do not become fallback success.

The positive test uses 19 successive single-page O_DSYNC calls on one FD, first creating widely separated islands, proceeding across the capacity boundary, then modifying an intervening cluster so exchanges fit again. It checks every actual choice against a separate native FILE codec, clean cold handoff, complete data in both files, bitmap, bystanders and unrelated regions. There is deliberately no promise that an arbitrary dirty batch, unaligned I/O, allocator or power-loss case has now been qualified.
