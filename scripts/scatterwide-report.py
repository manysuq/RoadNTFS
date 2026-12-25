#!/usr/bin/env python3
"""Summarize every paired benchmark sample; no selective workload removal."""
import argparse,pathlib,re,statistics,collections
ROW=re.compile(r"^SWBENCH driver=(\S+) workload=(\S+) rep=(\d+) ms=([\d.]+) bytes=(\d+)$",re.M)
DRIVERS=("stable32","raw32","raw64","raw128","ntfs3")
WORK=("seq4k256","window-random4k256","random4k128","partial257x128","odsync4k64","seq4k1024","random4k512","partial257x1024","repeat-random4k1024")
def main():
    p=argparse.ArgumentParser();p.add_argument("logs",nargs="+",type=pathlib.Path);p.add_argument("--tsv",type=pathlib.Path);a=p.parse_args()
    grouped=collections.defaultdict(list);per=collections.defaultdict(list);sizes={};rows=[];hashes=set()
    for run,log in enumerate(a.logs,1):
        t=log.read_text();assert "SWBENCH_SUITE=PASS" in t,log
        m=re.search(r"Exact stable baseline source f7d0a4b module SHA256:\s*([0-9a-f]{64})",t);assert m,log;hashes.add(m[1])
        samples=ROW.findall(t);assert len(samples)==225 and len({tuple(s[:3]) for s in samples})==225,log
        for driver,work,rep,ms,n in samples:
            assert driver in DRIVERS and work in WORK and 0<=int(rep)<5 and float(ms)>0
            n=int(n);old=sizes.setdefault(work,n);assert old==n
            v=float(ms);grouped[work,driver].append(v);per[run,work,driver].append(v);rows.append((run,rep,driver,work,ms,n))
    assert len(hashes)==1
    assert all(len(grouped[w,d])==len(a.logs)*5 for w in WORK for d in DRIVERS)
    if a.tsv:
        a.tsv.write_text("run\trep\tdriver\tworkload\tms\tbytes\n"+"".join("\t".join(map(str,row))+"\n" for row in rows))
    print(f"{len(rows)} samples, {len(a.logs)} independent paired QEMU boots, 5 rotated repeats per mode/workload per boot. Stable module SHA256 {hashes.pop()}.")
    print("\nAll-sample medians in milliseconds (lower is better). Logical accepted MiB/s includes repeated writes and final fsync, not physical device bytes.")
    print("| Workload | Stable32 ms | New32 ms | 64 ms | 128 ms | ntfs3 ms | Stable / 128 | ntfs3 / 128 | 128 MiB/s |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for w in WORK:
        x,y,z,q,n=(statistics.median(grouped[w,d]) for d in DRIVERS)
        print(f"| {w} | {x:.3f} | {y:.3f} | {z:.3f} | {q:.3f} | {n:.3f} | {x/q:.2f}x | {n/q:.2f}x | {sizes[w]*1000/q/1024**2:.2f} |")
    print("\nEach boot's median native / wide128 time ratio (>1 means wide128 was faster in this paired workload):")
    print("| Workload | "+" | ".join(f"Boot {i}" for i in range(1,len(a.logs)+1))+" |")
    print("|---|"+"---:|"*len(a.logs))
    for w in WORK:
        print("| "+w+" | "+" | ".join(f"{statistics.median(per[i,w,'ntfs3'])/statistics.median(per[i,w,'raw128']):.2f}x" for i in range(1,len(a.logs)+1))+" |")
if __name__=="__main__":main()
