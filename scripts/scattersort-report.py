#!/usr/bin/env python3
import argparse,pathlib,re,statistics,collections
ROW=re.compile(r"^SORTBENCH driver=(\S+) workload=(\S+) rep=(\d+) ms=([\d.]+) bytes=(\d+)$",re.M)
DRIVERS=("unsorted32","sorted32","unsorted64","sorted64","unsorted128","sorted128","ntfs3")
WORK=("seq4k256","window-random4k256","random4k128","partial257x128","odsync4k64","seq4k1024","random4k512","partial257x1024","repeat-random4k1024")
def main():
 p=argparse.ArgumentParser();p.add_argument("logs",nargs="+",type=pathlib.Path);p.add_argument("--tsv",type=pathlib.Path);a=p.parse_args();d=collections.defaultdict(list);per=collections.defaultdict(list);rows=[];hashes=set()
 for run,log in enumerate(a.logs,1):
  t=log.read_text();assert "SORTBENCH_SUITE=PASS" in t,log
  h=re.search(r"Exact unsorted baseline source e6198ff module SHA256:\s*([0-9a-f]{64})",t);assert h;hashes.add(h[1])
  samples=ROW.findall(t);assert len(samples)==441 and len({tuple(r[:3]) for r in samples})==441
  for driver,work,rep,ms,n in samples:
   assert driver in DRIVERS and work in WORK and 0<=int(rep)<7 and float(ms)>0
   v=float(ms);d[work,driver].append(v);per[run,work,driver].append(v);rows.append((run,rep,driver,work,ms,n))
 assert len(hashes)==1 and all(len(d[w,m])==7*len(a.logs) for w in WORK for m in DRIVERS)
 if a.tsv:a.tsv.write_text("run\trep\tdriver\tworkload\tms\tbytes\n"+"".join("\t".join(map(str,r))+"\n" for r in rows))
 print(f"{len(rows)} paired samples across {len(a.logs)} independent guest boots; unsorted module SHA256 {hashes.pop()}. Lower median ms is better.")
 print("| Workload | U32 | S32 | U64 | S64 | U128 | S128 | ntfs3 | U32 / S32 | U64 / S64 | U128 / S128 |")
 print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
 for w in WORK:
  u32,s32,u64,s64,u128,s128,native=[statistics.median(d[w,m]) for m in DRIVERS]
  print(f"| {w} | {u32:.3f} | {s32:.3f} | {u64:.3f} | {s64:.3f} | {u128:.3f} | {s128:.3f} | {native:.3f} | {u32/s32:.2f}x | {u64/s64:.2f}x | {u128/s128:.2f}x |")
 print("\nPer-boot unsorted128 / sorted128 median ratios:")
 for w in WORK: print(w,", ".join(f"{statistics.median(per[i,w,'unsorted128'])/statistics.median(per[i,w,'sorted128']):.2f}x" for i in range(1,len(a.logs)+1)))
if __name__=="__main__":main()
