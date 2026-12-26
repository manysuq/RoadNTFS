# Explicit packed checkpoint high-water experiment

Base `22458bb`, the actual tested same-anchor packed DATA-only kernel prototype. New explicit mount policy `experimental_redo_packed_highwater` changes only the async occupancy trigger: 12/14 epochs or 193/258 payload blocks, vs the existing 7/14 and 129/258. The 100 ms first-pending timer, exact old-free admission bounds, background snapshot, recovery/selected-tail guard, ordered payload→flush→certificate→flush ACK and home→flush→tail→flush retirement are unchanged. Existing default policy is unchanged. No wire format change. A different live-superblock policy or online reconfiguration is refused. Post-preflight capacity invariant failures latch instead of splitting or falsely progressing.

Private QEMU on cloned 64 MiB regular images only, no host load/mount/device. Kbuild/MODPOST/BTF clean; full parser suite 155 passed, 2 historical ignored, including exact threshold regression. Normal module SHA256 `c7b160bf9c73a8655b2ddedcee02ea647e71a2b9ce722bfc242200fb8fc25aa2`, preserved `tmp/binaries/packed-highwater-normal.ko`; separate delayed test-only SHA `7d8544ee111604bb888f23dd6fcd444b147a1556b74a8038905ef6a29a889740`, preserved `tmp/binaries/packed-highwater-delay-test-only.ko`. Normal rebuild byte-identical.

- `tmp/highwater-normal-suite.log`: PASS, `tmp/redo-packed-high-normal-suite-kfhmaloc`; actual small/large/multiowner clean exact native, policy mismatch refused, control and singleton. Large peak 8 epochs/48 members/200 pool blocks, 266 cumulative payload blocks, 2 retires.
- `tmp/highwater-half-regression.log`: PASS, `tmp/redo-packed-normal-suite-agbhqijg`; existing policy same tests.
- `tmp/highwater-delayed-suite.log`: PASS, `tmp/redo-packed-high-delayed-suite-594dras2`; first 8 and multiowner ACK cut with raw old home, exact native recovery, payload/certificate/write errors old or complete unacknowledged new, background home/tail failures and terminal 24-caller pressure. Actual trace payload completion→first FF→certificate→second FF EIO.
- Smoke 9/9 exact, `tmp/packed-bench-suite-2itk0aqi/matrix.csv`: both policies vs native, three workloads. Smoke only, not qualified timings.

Matched repeated timing follows. Do not equate this restricted private journal to native NTFS $LogFile or production-ready metadata/write support.
