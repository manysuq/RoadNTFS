# Explicit packed checkpoint high-water experiment

Base `22458bb`, the actual tested same-anchor packed DATA-only kernel prototype. New explicit mount policy `experimental_redo_packed_highwater` changes only the async occupancy trigger: 12/14 epochs or 193/258 payload blocks, vs the existing 7/14 and 129/258. The 100 ms first-pending timer, exact old-free admission bounds, background snapshot, recovery/selected-tail guard, ordered payload→flush→certificate→flush ACK and home→flush→tail→flush retirement are unchanged. Existing default policy is unchanged. No wire format change. A different live-superblock policy or online reconfiguration is refused. Post-preflight capacity invariant failures latch instead of splitting or falsely progressing.

Private QEMU on cloned 64 MiB regular images only, no host load/mount/device. Kbuild/MODPOST/BTF clean; full parser suite 155 passed, 2 historical ignored, including exact threshold regression. Normal module SHA256 `c7b160bf9c73a8655b2ddedcee02ea647e71a2b9ce722bfc242200fb8fc25aa2`, preserved `tmp/binaries/packed-highwater-normal.ko`; separate delayed test-only SHA `7d8544ee111604bb888f23dd6fcd444b147a1556b74a8038905ef6a29a889740`, preserved `tmp/binaries/packed-highwater-delay-test-only.ko`. Normal rebuild byte-identical.

- `tmp/highwater-normal-suite.log`: PASS, `tmp/redo-packed-high-normal-suite-kfhmaloc`; actual small/large/multiowner clean exact native, policy mismatch refused, control and singleton. Large peak 8 epochs/48 members/200 pool blocks, 266 cumulative payload blocks, 2 retires.
- `tmp/highwater-half-regression.log`: PASS, `tmp/redo-packed-normal-suite-agbhqijg`; existing policy same tests.
- `tmp/highwater-delayed-suite.log`: PASS, `tmp/redo-packed-high-delayed-suite-594dras2`; first 8 and multiowner ACK cut with raw old home, exact native recovery, payload/certificate/write errors old or complete unacknowledged new, background home/tail failures and terminal 24-caller pressure. Actual trace payload completion→first FF→certificate→second FF EIO.
- Smoke 9/9 exact, `tmp/packed-bench-suite-2itk0aqi/matrix.csv`: both policies vs native, three workloads. Smoke only, not qualified timings.

Matched repeated timing follows. Do not equate this restricted private journal to native NTFS $LogFile or production-ready metadata/write support.

## Qualified matched timing (108/108 exact)

`results/packed-highwater-matrix.csv` SHA256 `161cf60f7c115c9b24ebae9a65b9cd9a98c740d87cb608435f56f0ae872cd7f2`; transcript `tmp/highwater-matrix.log`, root `tmp/packed-bench-suite-268lgskb`. 6 randomized complete rounds, 1/32 physical-run layouts, identical pinned seeds and same clean normal module for both policies, kernel ntfs3 native control. Each original O_DSYNC pwrite + fsync + syncfs, warm input/read, independent final native/raw exact. Sustained is 16 repeats and complete close/unmount/drain, not just ACK latency. Same 274×4K anchor, no weaker barrier/durability settings. Native ordinary in-place data writes don't promise our complete-request old/new atomicity; restricted RoadNTFS DATA mode doesn't update native timestamps. Host Btrfs compressible deterministic data; not physical-device bandwidth.

| workload/runs | warm total half / high / native (ms) | sustained + final drain half / high / native (ms) | paired sustained high/half | paired high/native |
|---|---:|---:|---:|---:|
|8×4KiB / 1|8.195 / 8.266 / 9.035|194.168 / 189.737 / 170.009|0.956 (4/6)|1.097 (0/6)|
|8×4KiB / 32|8.183 / 8.529 / 8.670|187.575 / 181.220 / 171.537|0.969 (5/6)|1.075 (0/6)|
|8×16KiB / 1|9.625 / 9.481 / 10.692|226.525 / 215.810 / 177.838|0.937 (5/6)|1.227 (0/6)|
|8×16KiB / 32|9.911 / 9.814 / 11.286|231.406 / 225.129 / 193.421|0.964 (5/6)|1.177 (0/6)|
|serial128KiB / 1|7.900 / 8.123 / 3.908|165.972 / 160.164 / 71.828|0.979 (5/6)|2.233 (0/6)|
|serial128KiB / 32|8.199 / 8.355 / 5.003|170.071 / 159.521 / 89.210|0.948 (6/6)|1.788 (0/6)|

Median small highwater peak 11 epochs/80 members/90.5 pool; retires 2 vs 3.5/3, sectors 1456/1448 vs1572/1512, flushes40/39 vs44/40. Wide highwater peak8.5/8 epochs,56 members,232 pool; retires3 vs5, sectors5176 vs5704, flushes42 vs46. Serial highwater peak7 epochs/231 pool, retires3 vs5, sectors5144 vs5672, flush38 vs42. Sustained p95 ACK highwater small12.240/10.768 vs native8.282/8.654ms; wide15.517/14.338 vs8.400/9.709; serial13.822/13.484 vs3.851/5.126. No universal parity: warm concurrent samples close or sometimes quicker, sustained small still 7.5–9.7% slower, wide 17.7–22.7%, serial much slower. Severe actual round1 serial 1-run highwater outlier warm82.908ms, sustained1143.720ms (paired high/half6.870×) retained without attribution. Keep explicit policy, rather than claim universal default advantage. Independently recomputed by peer.
