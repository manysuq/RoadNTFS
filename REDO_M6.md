# M6 actual adjacent synchronous requests in async redo

Existing explicit experimental_group_commit (static bounded jiffy) and
experimental_adaptive_group_commit (cold direct, finite hint credits)
now independently accepted with async redo only, in addition to old undo.
No old batch flags allowed with redo; synchronous redo and simultaneous
group policies refused; same active SB rejects policy change. No changed
journal format, no independent markers grouped into an unordered flush.
Existing eligibility, exact same-file, thread-group, credentials,
I/O flags/priority, adjacency, aligned ≤64KiB each and ≤128KiB union.
Combined rechecks original file/size/ownership/mapping and data proof;
one normal contiguous logical redo record independently recoverable.
Both callers acknowledged only after same marker durable; after any
attempted failure neither retries separately. Unmerged preflight miss
uses original checked individual paths. Async overlay and later clean
home checkpoint unchanged. Static waiting opt-in; adaptive cold direct.

Actual Kbuild success without new warnings, M6 private QEMU suite PASS,
root tmp/redo-group-suite-9g3swv76, tmp/redo-m6-suite2.log. On 32-run
ordinary initialized file both real pthread callers (same O_DSYNC FD)
return exactly 64KiB, both fsync+syncfs succeed, complete overlay read
exact before abrupt cut. Raw home unchanged, exactly one seq1 marker,
32 postimages with exact logical/physical plan/data/CRC; synchronous
independent recovery then native RO exact new bytes/whole image.
Separate actual combined merged payload WRITE error: both EIO, exactly
one attempted group (no split retry), no marker or home changes, exact
old native recovery and error latch. Same-SB incompatible policies
refused; identical mode reattach succeeds. Nonadjacent requests and
separately opened FDs no group (four durable original transactions);
adaptive solo direct two original transactions, no hints/wait. All
normal exact independent image checks. Previous Rust model suite
unchanged (126 passed, 2 historical ignored).
Verified module tmp/binaries/redo-m6-verified.ko SHA256
9d7724b985a4ae96d909c11b65dc56036f5da8104bd2d2bbff967db06574e543.
No host install/mount, no native $LogFile or production claim.
