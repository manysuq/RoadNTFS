#!/usr/bin/env python3
"""Verify complete actual kernel matched redo/native matrix and saved guest result logs, without mounting anything."""
import argparse
import csv
import hashlib
import pathlib
import re
from collections import defaultdict
from statistics import median
CASES={(r,l,m) for r in range(1,7) for l in (1,32) for m in ("sync","async","native")}
TC=("TOTAL_NS","PWRITE_NS","FSYNC_NS","SYNCFS_NS","READ_IOS","WRITE_IOS","WRITE_SECTORS","FLUSH_IOS","READ_IO_MS","WRITE_IO_MS","FLUSH_IO_MS")
FC=tuple(p+"_"+k for p in ("FIRST","WARM") for k in TC)+("SUSTAIN_WRITE_NS","DRAIN_NS","SUSTAIN_TOTAL_NS","SUSTAIN_WRITE_IOS","SUSTAIN_WRITE_SECTORS","SUSTAIN_FLUSH_IOS")
def read_matrix(path, cases=CASES, fields=FC):
    out={}
    with path.open(newline="") as f:
        for i,row in enumerate(csv.DictReader(f),1):
            try:
                key=int(row["round"]),int(row["runs"]),row["mode"]
                if key not in cases or key in out: raise ValueError(f"{key}: unmatched or duplicate")
                x={k:int(row[k]) for k in fields}
                if min(x.values())<0 or min(x[k] for k in ("FIRST_TOTAL_NS","WARM_TOTAL_NS","SUSTAIN_TOTAL_NS"))<=0:
                    raise ValueError(f"{key}: invalid timing or counter")
                for phase in ("FIRST","WARM"):
                    if x[phase+"_TOTAL_NS"]!=sum(x[phase+"_"+k] for k in ("PWRITE_NS","FSYNC_NS","SYNCFS_NS")):
                        raise ValueError(f"{key}: {phase} subinterval sum differs")
                if x["SUSTAIN_TOTAL_NS"]!=x["SUSTAIN_WRITE_NS"]+x["DRAIN_NS"]:
                    raise ValueError(f"{key}: missing drain")
                if "SKIPPED" in x and not (0<=x["SKIPPED"]<=17 and (key[2] in ("both","coalesce","batch") or x["SKIPPED"]==0)):
                    raise ValueError(f"{key}: impossible checkpoint skip count")
                out[key]=x
            except (TypeError,KeyError,ValueError) as e:
                raise ValueError(f"row {i}: {e}") from e
    if missing:=cases-set(out):raise ValueError(f"incomplete matrix ({len(out)}/{len(cases)}), {len(missing)} rows missing")
    return out

def verify_logs(data,tmp):
    # Cross-check each complete CSV sample against a distinct saved guest
    # transcript, not merely derived columns. Prior/aborted logs with other
    # timings don't match; duplicate matches are reported as ambiguity.
    log_by_mode=defaultdict(list)
    fields=tuple(next(iter(data.values())))
    for mode in sorted({m for _,_,m in data}):
        for p in sorted(tmp.glob(f"redo-bench-{mode}-*.log")):
            s=p.read_text()
            if "REDO_BENCH_GUEST=PASS" not in s:continue
            if "PASS: durable clean writer unmount / final drain" not in s or "PASS: fresh stock native RO remount" not in s:
                continue
            try:x={k:int(re.search(r"^"+k+r"=(\d+)\s*$",s,re.M).group(1)) for k in fields}
            except AttributeError:continue
            log_by_mode[mode].append((p,x))
    seen=set()
    for (r,l,mode),x in data.items():
        matches=[p for p,y in log_by_mode[mode] if y==x]
        if len(matches)!=1 or matches[0] in seen:raise ValueError(f"missing/ambiguous independent guest logs for {(r,l,mode)} ({len(matches)})")
        seen.add(matches[0])
    print(f"{len(seen)}/{len(data)} complete CSV rows exactly matched distinct successful guest transcripts")

def verify_seeds(tmp,seed_dir):
    text=(tmp/"redo-bench-prep.log").read_text()
    for n in (1,32):
        m=re.search(fr"^REDO_BENCH_SEED {n} .*? ([0-9a-f]{{64}})\s*$",text,re.M)
        if not m:raise ValueError(f"prep log missing seed {n}")
        h=hashlib.sha256()
        with (seed_dir/f"seed-{n}"/"volume.img").open("rb") as f:
            while c:=f.read(1024*1024):h.update(c)
        if h.hexdigest()!=m.group(1):raise ValueError(f"prepared seed {n} changed")
        print(f"seed {n}: original prep SHA verified")
    
def show(data):
    print("Actual matched experimental kernel redo and stock ntfs3 in private same-seed QEMU guest.")
    print("FIRST is first verified write on an already read/warmed open file. SUSTAIN repeats same 128KiB region 16 times, includes close+final drain/unmount. Six independent rounds; medians, not p99.")
    print("runs mode first_total_ms warm_ack_ms warm_total_ms sustain_write_ms final_drain_ms sustain_total_ms sustain_logical_MiB/s sustained_flushes")
    for l in (1,32):
        for m in ("sync","async","native"):
            v=[data[r,l,m] for r in range(1,7)]
            cols=("FIRST_TOTAL_NS","WARM_PWRITE_NS","WARM_TOTAL_NS","SUSTAIN_WRITE_NS","DRAIN_NS","SUSTAIN_TOTAL_NS")
            meds=[median(y[k] for y in v)/1e6 for k in cols]
            print(l,m,*(f"{a:.3f}" for a in meds),f"{median(2e9/y['SUSTAIN_TOTAL_NS'] for y in v):.3f}",f"{median(y['SUSTAIN_FLUSH_IOS'] for y in v):.1f}")
        for ref in ("native","sync"):
            for col in ("WARM_PWRITE_NS","WARM_TOTAL_NS","SUSTAIN_TOTAL_NS"):
                ratio=[data[r,l,"async"][col]/data[r,l,ref][col] for r in range(1,7)]
                print(f"runs={l} async/{ref} {col}: median paired ratio={median(ratio):.3f} range=[{min(ratio):.3f},{max(ratio):.3f}] async faster {sum(v<1 for v in ratio)}/6")
    print("Native and private full-data redo have differing crash-before-ACK and metadata semantics. No broad driver parity claim outside measured profile.")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("csv",type=pathlib.Path);p.add_argument("seed_dir",type=pathlib.Path);a=p.parse_args()
    try:
        x=read_matrix(a.csv)
        tmp=a.csv.parent.parent
        verify_logs(x,tmp);verify_seeds(tmp,a.seed_dir);show(x)
    except (OSError,ValueError) as exc:p.exit(2,f"no verdict: {exc}\n")
