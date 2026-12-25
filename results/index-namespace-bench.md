# Matched namespace operations: experimental Rust vs kernel ntfs3

Driver baseline: commit 728f8d3 (including kinds37/38). Actual Arch
7.3.8 kernel guests on the user's host, private 128 MiB regular synthetic
NTFS image with native-preallocated MFT slots and reserved journal.
Each of five runs used two byte-identical fresh clones in the same
2-vCPU QEMU guest pinned to CPU10-11, alternating Rust/native execution
order. Other experiments ran on the host concurrently; paired design
and ranges below expose rather than hide contention. Timings exclude
guest boot/load/mount, and native read-only remounts of both resulting
images verified the exact same 160 surviving regular names and sizes.
The source fixture was SHA-verified unchanged.

Both drivers receive the same successful explicit calls:
- 30 mkdir/rmdir pairs, syncfs after each operation;
- 170 O_CREAT/O_EXCL calls, fsync(file) then close and syncfs(parent fd);
- 30 forward/backward rename pairs each within a leaf, across leaves,
  and at an internal key, fsync(target file) and syncfs after each;
- 30 grow/truncate pairs at the allocated internal separator,
  fsync(file) and syncfs after each;
- 10 selected leaf-file unlinks, syncfs after each.
Rust currently lacks directory-fd fsync, so both use syncfs for
explicit common filesystem barriers. All calls succeeded and all
ten post-run stock remount verifications passed.

Median milliseconds per individual operation, with min--max across
the 5 matched repetitions:

| Workload | Rust median [min--max] | ntfs3 median [min--max] | Rust/native time |
|---|---:|---:|---:|
| create | 35.536 [20.251--56.468] | 6.809 [5.449--16.590] | 5.22x |
| mkdir/rmdir | 17.044 [16.018--104.897] | 3.505 [3.143--33.169] | 4.86x |
| same-leaf rename | 20.104 [19.025--67.454] | 3.855 [3.521--5.072] | 5.22x |
| cross-leaf rename | 26.724 [24.086--30.178] | 3.574 [3.391--4.594] | 7.48x |
| internal separator rename | 25.254 [21.054--117.832] | 3.718 [3.633--4.784] | 6.79x |
| internal separator resize | 69.547 [25.201--150.762] | 3.313 [3.197--4.696] | 20.99x |
| unlink | 20.920 [19.598--25.196] | 3.070 [2.912--3.447] | 6.82x |

The prototype is slower for this explicit synchronized namespace
workload. Internal separator resize is particularly variable; no
unsupported precise attribution is made from these paired totals.
While both receive the same fsync/syncfs calls, the custom Rust undo
journal has stricter synchronous old/new payload and metadata dependency
barriers plus a complete corruption/ownership audit, unlike the stock
driver's native durability/cache contract. These numbers compare actual
API completion time, not equivalent physical crash-consistency guarantees
or a production filesystem performance claim. Raw samples are in
[index-namespace-bench.txt](index-namespace-bench.txt).
