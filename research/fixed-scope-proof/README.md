# One native write proof for two spans under one lock

The F-only pipeline needs a plan for the new user span and for the previous
already selected WAL. Independently proving them every time repeats the same
mapping construction and write-ownership census for the same inode while the
mount write lock is continuously held. No device write or lock release lies
between these observations.

Here an optional FFI entry derives both checked plans from one exact native
FileMapping and the existing full verify_write_mapping procedure. It writes
neither output plan until both spans succeed. The caller still verifies
the reciprocal target and scratch runlists, checks both spans, reads the
previous selected payload and compares its retained identity, and validates
the native HOME and new payload bytes. The view is neither retained across
calls nor trusted across fsyncs; a new request starts a new native census.

The unaligned ordinary seven-write real guest + two clean sessions passed
with full 88 KiB control bytes, both native files, unchanged bitmap and stock
ntfs3. This says nothing yet about faster fsyncs; paired.py rotates separate
and shared calls in the *same* binary against stock and includes final drain.
