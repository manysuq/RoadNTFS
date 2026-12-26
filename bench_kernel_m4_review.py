#!/usr/bin/env python3
"""Independent full M4 kernel QEMU timing and guest log checker."""
import argparse
from pathlib import Path
from statistics import median
from bench_kernel_review import read_matrix,verify_logs,verify_seeds,FC
MODES=("async","coalesce","both","native")
CASES={(r,l,m) for r in range(1,7) for l in (1,32) for m in MODES}
def show(data):
    print("Actual kernel M4 profile, same strict redo persistence, native control; no broader parity inference.")
    print("runs mode Ffirst_ms Warm_ack_ms Warm_total_ms Repeat16_total_ms Drain_ms Repeat16_MiB/s Repeat16_sectors Repeat16_flushes Skipped_records_18_calls")
    for l in (1,32):
        for m in MODES:
            v=[data[r,l,m] for r in range(1,7)]
            cols=("FIRST_TOTAL_NS","WARM_PWRITE_NS","WARM_TOTAL_NS","SUSTAIN_TOTAL_NS","DRAIN_NS")
            meds=[median(y[k] for y in v)/1e6 for k in cols]
            print(l,m,*(f"{a:.3f}" for a in meds),f"{median(2e9/y['SUSTAIN_TOTAL_NS'] for y in v):.3f}",
                  *(f"{median(y[k] for y in v):.1f}" for k in ("SUSTAIN_WRITE_SECTORS","SUSTAIN_FLUSH_IOS","SKIPPED")))
        for cand,ref in (("coalesce","async"),("both","coalesce"),("both","async"),("both","native")):
            for col in ("WARM_TOTAL_NS","SUSTAIN_TOTAL_NS"):
                ratio=[data[r,l,cand][col]/data[r,l,ref][col] for r in range(1,7)]
                print(f"runs={l} {cand}/{ref} {col}: median paired ratio={median(ratio):.3f} range=[{min(ratio):.3f},{max(ratio):.3f}] faster {sum(v<1 for v in ratio)}/6")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("csv",type=Path);p.add_argument("seed_dir",type=Path);a=p.parse_args()
    try:
        x=read_matrix(a.csv,CASES,FC+("SKIPPED",))
        tmp=a.csv.parent.parent;verify_logs(x,tmp);verify_seeds(tmp,a.seed_dir);show(x)
    except (OSError,ValueError) as exc:p.exit(2,f"no verdict: {exc}")
