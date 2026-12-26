#!/usr/bin/env python3
"""Read only complete varied-byte synthetic worker/group matrix. No native driver verdict."""
from pathlib import Path
from statistics import median
import csv
import math
import argparse

CASES={(r,t,m) for r in range(1,7) for t in (1,2,4) for m in ("direct","group")}
def checked(path):
    data={}
    with path.open(newline="") as file:
        for i,row in enumerate(csv.DictReader(file),1):
            try:
                ints=lambda *names: tuple(int(row[n]) for n in names)
                r,t=ints("round","threads");m=row["mode"];key=r,t,m
                if key not in CASES or key in data: raise ValueError(f"{key}: unexpected/duplicate case")
                calls,tx,pairs,cp,writes,flushes,gq,pending,waits=ints("calls","transactions","pairs","checkpoints","writes","flushes","max_group_queue","max_pending","admission_waits")
                if calls!=512 or row["verified"]!="PASS": raise ValueError(f"{key}: bad workload or unverified")
                if not (0<=pairs<=calls//2 and tx==calls-pairs): raise ValueError(f"{key}: group accounting")
                if (m=="direct" or t==1) and (pairs or gq): raise ValueError(f"{key}: spurious grouping")
                if not(0<=gq<=4 and 0<pending<=16 and 0<=waits<=tx and (tx+15)//16<=cp<=tx):
                    raise ValueError(f"{key}: queue/checkpoint counters out of bounds")
                if writes!=2*calls*16+2*tx+cp or flushes!=2*tx+2*cp:
                    raise ValueError(f"{key}: stable backend accounting")
                number_cols=("elapsed_ms","throughput_mibps","ack_p50_ms","ack_p95_ms","ack_p99_ms")
                numbers={n:float(row[n]) for n in number_cols}
                if not all(math.isfinite(x) and x>0 for x in numbers.values()):raise ValueError("invalid timing")
                if not(numbers["ack_p50_ms"]<=numbers["ack_p95_ms"]<=numbers["ack_p99_ms"]<=numbers["elapsed_ms"]):
                    raise ValueError("invalid latency distribution")
                if abs(32000/numbers["elapsed_ms"]-numbers["throughput_mibps"])>0.00055:
                    raise ValueError(f"{key}: elapsed/logical bytes mismatch")
                data[key]=numbers|{"pairs":pairs,"flushes":flushes,"checkpoints":cp,"max_pending":pending,"admission_waits":waits}
            except (TypeError,KeyError,ValueError) as e:
                raise ValueError(f"row {i}: {e}") from e
    if missing:=CASES-set(data):raise ValueError(f"incomplete matrix ({len(data)}/36), {len(missing)} rows missing")
    return data

def show(data):
    print("Btrfs private regular-file, same strict redo protocol; varied-byte full postimages, disjoint targets.")
    print("Throughput includes final durable drain. Report medians of separate run percentiles, not pooled.")
    print("threads mode logical_MiB/s pair_groups median_flushes median_checkpoints ack_p50_ms ack_p95_ms ack_p99_ms")
    for t in (1,2,4):
        for m in ("direct","group"):
            vals=[data[r,t,m] for r in range(1,7)]
            cols=("throughput_mibps","pairs","flushes","checkpoints","ack_p50_ms","ack_p95_ms","ack_p99_ms")
            print(t,m,*(f"{median(x[col] for x in vals):.3f}" for col in cols))
        base=[data[r,t,"direct"] for r in range(1,7)]
        new=[data[r,t,"group"] for r in range(1,7)]
        ratio=[a["elapsed_ms"]/b["elapsed_ms"] for a,b in zip(base,new)]
        tail=[b["ack_p99_ms"]/a["ack_p99_ms"] for a,b in zip(base,new)]
        print(f"threads={t} paired median speedup {median(ratio):.3f}, range [{min(ratio):.3f},{max(ratio):.3f}], faster rounds={sum(v>1 for v in ratio)}/6; paired median p99 ratio {median(tail):.3f}, summed actual pair groups {sum(x['pairs'] for x in new)}")
    print("Not NTFS/ntfs3, not physical bandwidth or hardware power-failure proof.")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("csv",type=Path);args=p.parse_args()
    try: show(checked(args.csv))
    except (OSError,ValueError) as exc: p.exit(2,f"no verdict: {exc}\n")
