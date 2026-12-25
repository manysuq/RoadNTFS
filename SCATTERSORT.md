# Independent physical submission ordering experiment

Base: `e6198ff` optional bounded raw32/64/128 scatter implementation.
Code-only experiment `cdf5af1` reuses the already computed physical buffer
lock order for submission of marker-free raw buffered blocks. Original
slot-to-buffer/source association, full validation and wait for every buffer
remain unchanged. Adjacent physical raw data may therefore merge more easily
in the block layer; there is no ordering or durability promise inside an
unsynced raw batch. Journal and ordinary synchronous paths retain their
original order. Default raw capacity remains 32, no new option.

Actual expanded test suite includes every prior 22 64/128 scenario plus a
native-created fragmented file with 96 permuted logical blocks across two
physical runlist extents, exact whole-image and independent ntfscat proof for
each capacity. It uses only fresh synthetic regular images in QEMU; never
mount or load either module on the host. Existing default32 and strict deferred
suites also run to catch shared submission-path regressions.

`RNTFS_CPUSET=6-7 python scripts/scattersort-bench.py` compares the exact
prior unsorted module `e6198ff` and sorted experiment at each of 32/64/128
slots plus stock ntfs3 in one QEMU guest with identical initial files. The
modules have the same name and are loaded/unloaded sequentially in the guest
outside timed I/O. Seven rotated repeats put each driver in every order
position once; all nine workloads retain their durable pwrite+final-fsync
semantics and independent raw/data oracles. No selective benchmark omission.
The report script retains every sample. Performance results are not claimed
until benchmark completion.
