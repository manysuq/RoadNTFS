#!/usr/bin/env python3
"""Verify complete sibling WAL-file benchmark CSV and summarize paired run ratios.
No filesystem-driver code or NTFS volumes are accessed. Prints no partial verdict.
"""
import argparse
import csv
import math
from pathlib import Path
from statistics import median

CASES = {(r,w,k) for r in range(1,7) for w in ["disjoint","hot"] for k in [1,4,8,16]}
def parse(path):
    with path.open(newline="") as s:
        rows = list(csv.DictReader(s))
    data = {}
    for raw in rows:
        try:
            r,k,n,im = (int(raw[p]) for p in ("round","batch","transactions","images"))
            w = raw["workload"]
            key=(r,w,k)
            if key not in CASES or key in data: raise ValueError(f"unknown or duplicate key {key}")
            if (n,im)!=(512,16) or raw["verified"]!="PASS": raise ValueError(f"{key}: wrong workload or not verified")
            checkpoints=(n+k-1)//k
            counts=tuple(int(raw[p]) for p in ("checkpoints","flushes","writes"))
            expected=(checkpoints,2*n+2*checkpoints,n*(im+2)+im*(n if w=="disjoint" else checkpoints)+checkpoints)
            if counts != expected: raise ValueError(f"{key}: actual counts {counts}, expected {expected}")
            numbers={p:float(raw[p]) for p in raw if p.endswith("_ms") or p=="throughput_mibps"}
            if not all(math.isfinite(x) and x>0 for x in numbers.values()): raise ValueError(f"{key}: invalid timing")
            for kind in ("commit","interack"):
                a,b,c=(numbers[f"{kind}_p{i}_ms"] for i in [50,95,99])
                if not a<=b<=c: raise ValueError(f"{key}: invalid quantile ordering")
            for q in (50,95,99):
                if numbers[f"interack_p{q}_ms"] < numbers[f"commit_p{q}_ms"]:
                    raise ValueError(f"{key}: inter-ACK must include service")
            if numbers["checkpoint_p50_ms"] > numbers["checkpoint_p99_ms"]: raise ValueError(f"{key}: bad checkpoint quantiles")
            elapsed=numbers["elapsed_ms"]
            mib=n*im*4096 / 2**20
            if abs(numbers["throughput_mibps"] - mib/(elapsed/1000)) > 0.00055:
                raise ValueError(f"{key}: throughput does not match counted bytes and wall time")
            data[key]=numbers
        except (TypeError,KeyError,ValueError) as e:
            raise ValueError(f"invalid row {len(data)+1}: {e}") from e
    if missing:=CASES-set(data): raise ValueError(f"incomplete matrix ({len(data)}/48), {len(missing)} rows missing")
    return data

def report(data):
    print("Only serial userspace WAL regular-file policy cost (Btrfs); no native ntfs3 comparison.")
    print("Medians across six independent run summaries, not pooled per-operation percentiles.")
    print("workload batch logical_MiB/s median_paired_speedup [min,max] wins/6 interACK_p95_ms interACK_p99_ms p99_ratio_to_b1")
    for w in ("disjoint","hot"):
        for k in (1,4,8,16):
            vals=[data[r,w,k] for r in range(1,7)]
            base=[data[r,w,1] for r in range(1,7)]
            ratios=[b["elapsed_ms"]/v["elapsed_ms"] for b,v in zip(base,vals)]
            p99=[v["interack_p99_ms"]/b["interack_p99_ms"] for b,v in zip(base,vals)]
            metric=lambda col: median(v[col] for v in vals)
            print(f"{w} {k} {metric('throughput_mibps'):.3f} {median(ratios):.3f} "
                  f"[{min(ratios):.3f},{max(ratios):.3f}] {sum(x>1 for x in ratios)}/6 "
                  f"{metric('interack_p95_ms'):.3f} {metric('interack_p99_ms'):.3f} {median(p99):.3f}")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("csv",type=Path);args=p.parse_args()
    try:report(parse(args.csv))
    except (OSError,ValueError) as exc:p.exit(2,f"no verdict: {exc}\n")
