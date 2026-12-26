#!/usr/bin/env python3
"""Read-only comparison of one historical RoadNTFS group-commit CSV, not a parity test."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

def compare(path, candidate, reference, phase, workload):
    with path.open(newline="") as file:
        reader = csv.DictReader(file)
        column = phase + "_TOTAL_NS"
        required = {"round", "runs", "variant", "workload", column}
        if not required <= set(reader.fieldnames or []):
            raise ValueError(f"unmatched CSV layout: expected {sorted(required)}")
        rows = list(reader)
    if candidate == reference:
        raise ValueError("two distinct drivers required")
    measurements = defaultdict(dict)
    for row in rows:
        driver = row["variant"]
        if row["workload"] != workload or driver not in (candidate, reference):
            continue
        key = (int(row["runs"]), int(row["round"]))
        t = int(row[column])
        if t <= 0 or driver in measurements[key]:
            raise ValueError(f"duplicate/missing timing at {key}/{driver}")
        measurements[key][driver] = t
    if not measurements:
        raise ValueError("no measurements; will not substitute another workload")
    group = defaultdict(list)
    for (layout, index), pair in sorted(measurements.items()):
        if set(pair) != {candidate, reference}:
            raise ValueError(f"missing matched variant at layout={layout}, round={index}")
        group[layout].append((pair[candidate],pair[reference]))
    print("Historical O_DSYNC pwrite+caller fsync/syncfs. No redo, standalone drain or parity verdict.")
    print("runs rounds candidate_median_ms native_or_reference_median_ms median_paired_latency_ratio")
    for run,xs in sorted(group.items()):
        print(f"{run:4d} {len(xs):6d} {median(x for x,_ in xs)/1e6:19.3f} "
              f"{median(y for _,y in xs)/1e6:29.3f} {median(x/y for x,y in xs):25.3f}")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv",type=Path)
    p.add_argument("--candidate", default="grouped")
    p.add_argument("--reference", default="native")
    p.add_argument("--workload", default="pair")
    p.add_argument("--phase", choices=("FIRST","WARM"),default="WARM")
    args = p.parse_args()
    try:
        compare(args.csv,args.candidate,args.reference,args.phase,args.workload)
    except (ValueError,OSError) as exc:
        p.exit(2,f"not comparable: {exc}\n")
