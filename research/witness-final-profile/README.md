# Final hot-path timing after #69

No changes to the admission checks, native byte layout, recovery gates or
I/O ordering: stage a separate build of #69 with observational timers.
`census` and `census_profile` use the identical module and all the same
native validation; only timing counters are enabled in the latter.
Distro ntfs3 runs the same workload.

All timings are elapsed wall on the guest monotonic clock. The counters
are inclusive where nested: publication includes allocation, plan,
expected, admission, source, OPEN/guard, old capture, DATA and D; native
admission includes cursor/HOME/parser/proof/full census. DATA and D
submission+completion include the plug and wait loop and overlap their
whole operation. The existing all-fences timer includes D and checkpoint
fences; do not add it again to decision. HOME includes checkpoint and
admission. fsync includes writepages/commit; mount/open and drain are
independently measured by the ordinary guest application. Guest CPU is
the process's CPU time including syscalls, not host QEMU or aggregate
guest CPU. The diskstats service-time fields can overlap.

Run from the public checkout in a disposable unprivileged QEMU lab
using the existing #69 toolchain and fixture environment:

```sh
python3 research/witness-final-profile/stage.py --out "$LAB/final-profile"
make -C "$RK_SWAP_MODULES/build" M="$LAB/final-profile" \
    RUSTC="$RK_SWAP_RUSTC" PAHOLE="$RK_SWAP_PAHOLE" -j2 modules
python3 research/witness-virtual/compare.py --fast-module "$LAB/final-profile/rust_ntfs.ko" \
    --transport --census --final-profile --trials 3
```

The runner's previous exact postimage oracle, independent native readonly
boot and unchanged clean Road reopen remain mandatory before each emitted
complete row. Collect only scrubbed complete paired cohorts with
`checkpoint.py`. Synthetic regular files only, no cuts or fault tests,
no real device, no atomic capability or recovery claim. The matching
Arch 7.3.8 build config examined during toolchain restore had
`CONFIG_BLK_DEV_WRITE_MOUNTED=y`; the unchanged runner does not override
it. This confirms why #70's write-exclusion guarantee is not available
even at ordinary raw-open boundary, independently of other writer gaps.
