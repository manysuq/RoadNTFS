#!/usr/bin/env python3
"""Independent matched real-kernel adjacent pair timing validator (no new device operation)."""
import argparse
import csv
import re
from pathlib import Path
from statistics import median
from collections import defaultdict
from bench_kernel_review import verify_seeds
MODES=("ungrouped","static","adaptive","native")
CASES={(r,l,m) for r in range(1,7) for l in (1,32) for m in MODES}
FIELDS=tuple(p+"_"+k for p in ("FIRST","WARM") for k in ("TOTAL_NS","A_PWRITE_NS","B_PWRITE_NS","A_TOTAL_NS","B_TOTAL_NS","READ_IOS","WRITE_IOS","WRITE_SECTORS","FLUSH_IOS"))+tuple("GROUP_"+k for k in ("PAIRS","ATTEMPTED","COMMITTED","UNMERGED","SOLO"))+tuple("ADAPTIVE_"+k for k in ("DIRECT","LEARNED","HINT"))+("SUSTAIN_WRITE_NS","DRAIN_NS","SUSTAIN_TOTAL_NS","SUSTAIN_WRITE_IOS","SUSTAIN_WRITE_SECTORS","SUSTAIN_FLUSH_IOS")
def read_matrix(path):
    out={}
    with path.open(newline="") as f:
        for i,row in enumerate(csv.DictReader(f),1):
            try:
                key=int(row["round"]),int(row["runs"]),row["mode"]
                if key not in CASES or key in out:raise ValueError(f"{key}: unmatched or duplicate")
                x={k:int(row[k]) for k in FIELDS}
                if min(x.values())<0 or min(x["FIRST_TOTAL_NS"],x["WARM_TOTAL_NS"],x["SUSTAIN_TOTAL_NS"])<=0:
                    raise ValueError(f"{key}: invalid timing or counter")
                for phase in ("FIRST","WARM"):
                    wall=x[phase+"_TOTAL_NS"]
                    for caller in ("A","B"):
                        if not 0<x[phase+"_"+caller+"_PWRITE_NS"]<=x[phase+"_"+caller+"_TOTAL_NS"]<=wall:
                            raise ValueError(f"{key}: impossible per-caller timing")
                if x["SUSTAIN_TOTAL_NS"]!=x["SUSTAIN_WRITE_NS"]+x["DRAIN_NS"]:raise ValueError(f"{key}: missing drain")
                p,a,c,u=(x["GROUP_"+k] for k in ("PAIRS","ATTEMPTED","COMMITTED","UNMERGED"))
                if not(0<=c==a<=p<=18 and p==c+u):raise ValueError(f"{key}: actual grouping counts")
                if key[2] in ("native","ungrouped") and any(x[k] for k in FIELDS if k.startswith(("GROUP_","ADAPTIVE_"))):raise ValueError(f"{key}: unexpected group")
                if key[2]=="static" and any(x[k] for k in FIELDS if k.startswith("ADAPTIVE_")):raise ValueError(f"{key}: unexpected adaptive count")
                out[key]=x
            except (TypeError,KeyError,ValueError) as e:
                raise ValueError(f"row {i}: {e}") from e
    if missing:=CASES-set(out):raise ValueError(f"incomplete matrix ({len(out)}/48), {len(missing)} rows missing")
    return out
def verify_logs(data,tmp):
    logs=defaultdict(list)
    for mode in MODES:
        for p in sorted(tmp.glob(f"redo-group-bench-{mode}-*.log")):
            s=p.read_text()
            if "GROUP_COMMIT_GUEST=PASS" not in s or "PASS: full sustained clean drain" not in s or "PASS: fresh stock native RO" not in s:
                continue
            try:x={k:int(re.search(r"^"+k+r"=(\d+)\s*$",s,re.M).group(1)) for k in FIELDS}
            except AttributeError:continue
            logs[mode].append((p,x))
    seen=set()
    for (r,l,mode),x in data.items():
        matches=[p for p,y in logs[mode] if y==x]
        if len(matches)!=1 or matches[0] in seen:raise ValueError(f"missing/ambiguous independent guest logs {(r,l,mode)} ({len(matches)})")
        seen.add(matches[0])
    print(f"{len(seen)}/48 rows exact distinct successful guest transcripts")
def show(data):
    print("Actual same-FD real concurrent adjacent 2×64KiB O_DSYNC callers, each fsync+syncfs. First pair after warm read; repeat16 pairs incl thread launches and final clean drain.")
    print("runs mode First_pair_ms Warm_pair_ms Warm_max_caller_ms Repeat16_pair_total_ms Drain_ms Logical_MiB/s Repeat16_sectors Repeat16_flushes Median_actual_groups_18_pairs")
    for l in (1,32):
        for m in MODES:
            vals=[data[r,l,m] for r in range(1,7)]
            cols=("FIRST_TOTAL_NS","WARM_TOTAL_NS","SUSTAIN_TOTAL_NS","DRAIN_NS")
            arr=[median(v[k] for v in vals)/1e6 for k in cols]
            maxcaller=median(max(v["WARM_A_TOTAL_NS"],v["WARM_B_TOTAL_NS"]) for v in vals)/1e6
            print(l,m,f"{arr[0]:.3f}",f"{arr[1]:.3f}",f"{maxcaller:.3f}",f"{arr[2]:.3f}",f"{arr[3]:.3f}",f"{median(2e9/v['SUSTAIN_TOTAL_NS'] for v in vals):.3f}",
                  *(f"{median(v[k] for v in vals):.1f}" for k in ("SUSTAIN_WRITE_SECTORS","SUSTAIN_FLUSH_IOS","GROUP_COMMITTED")))
        for cand,ref in (("static","ungrouped"),("adaptive","ungrouped"),("static","native"),("adaptive","native")):
            for col in ("FIRST_TOTAL_NS","WARM_TOTAL_NS","SUSTAIN_TOTAL_NS"):
                ratio=[data[r,l,cand][col]/data[r,l,ref][col] for r in range(1,7)]
                print(f"runs={l} {cand}/{ref} {col}: median paired ratio={median(ratio):.3f} range=[{min(ratio):.3f},{max(ratio):.3f}] faster {sum(v<1 for v in ratio)}/6")
    print("Paired concurrency only, not a comparison of single 64KiB or 128KiB calls; native crash/metadata scope differs.")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("csv",type=Path);p.add_argument("seed_dir",type=Path);a=p.parse_args()
    try:
        x=read_matrix(a.csv);tmp=a.csv.parent.parent;verify_logs(x,tmp);verify_seeds(tmp,a.seed_dir);show(x)
    except (OSError,ValueError) as exc:p.exit(2,f"no verdict: {exc}")
