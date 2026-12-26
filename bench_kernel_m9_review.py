#!/usr/bin/env python3
"""Independent exact-row verification, M9 hot/mixed, no guest execution."""
import argparse,csv,re
from pathlib import Path
from statistics import median
from bench_kernel_review import FC,verify_seeds
MODES=('merge','borrow','native','mixmerge','mixborrow','mixnative')
FIELDS=FC+('SKIPPED','OVERLAP_APPENDS','OVERLAP_HOME_ACKS','OVERLAP_PREFIXES','OVERLAP_SUFFIX','OVERLAP_WAITS','MERGED_OMITTED','MERGED_BATCHES','BORROW_FULL','BORROW_PARTIAL','BORROW_SCRATCH')
def review(p,log,seed):
    rows=list(csv.DictReader(p.open(newline='')));x={(int(r['round']),int(r['runs']),r['mode']):{k:int(r[k]) for k in FIELDS} for r in rows}
    assert len(rows)==len(x)==72 and set(x)=={(r,n,m) for r in range(1,7) for n in (1,32) for m in MODES}
    seen={};path=None;s=log.read_text();assert 'MODULE_SHA 6a953f1d3d2492b2060a259403fa9eb91632d7986c90f5b695fea1f2fcdf7cf3' in s
    for line in s.splitlines():
        if line.startswith('Log: '):path=Path(line[5:]);continue
        if not line.startswith('M7_MATCHED_INDEPENDENT_VERIFIED '):continue
        _,r,n,m=line.split();k=int(r),int(n),m;assert k in x and k not in seen and path not in seen.values() and path.parent.resolve()==log.parent.resolve() and path.name.startswith('redo-bench-'+m+'-')
        text=path.read_text();assert 'REDO_BENCH_GUEST=PASS' in text and 'PASS: durable clean writer unmount / final drain' in text and 'PASS: fresh stock native RO remount' in text and not re.search('BUG:|WARNING: CPU:|Kernel panic|Oops:',text)
        vals={q:int(re.search(r'^'+q+r'=(\d+)\s*$',text,re.M).group(1)) for q in x[k]};assert vals==x[k] and min(vals.values())>=0
        for phase in ('FIRST','WARM'):assert vals[phase+'_PWRITE_NS']>0 and vals[phase+'_TOTAL_NS']==sum(vals[phase+'_'+a] for a in ('PWRITE_NS','FSYNC_NS','SYNCFS_NS'))
        assert vals['SUSTAIN_WRITE_NS']>0 and vals['SUSTAIN_TOTAL_NS']==vals['SUSTAIN_WRITE_NS']+vals['DRAIN_NS']
        if 'merge' in m or 'borrow' in m:
            assert vals['MERGED_BATCHES']>0 and 'PASS: one durable merged summary' in text
            # 18 full 32-block writes or 2 full plus 64 mix of 8/1 block:
            total=352 if m.startswith('mix') else 576
            assert 0<=vals['MERGED_OMITTED']<total and total-vals['MERGED_OMITTED']<=32*vals['MERGED_BATCHES']
        else:assert vals['MERGED_BATCHES']==vals['MERGED_OMITTED']==0
        if 'borrow' in m:
            commits=66 if m.startswith('mix') else 18;assert vals['BORROW_FULL']==commits and vals['BORROW_PARTIAL']==0 and vals['BORROW_SCRATCH']==commits-1
        else: assert vals['BORROW_FULL']==vals['BORROW_PARTIAL']==vals['BORROW_SCRATCH']==0
        seen[k]=path;path=None
    assert len(seen)==72; print('72/72 exact chronological distinct guest PASS rows, all actual log metrics, normal module SHA, full drain and native reopens');verify_seeds(log.parent,seed)
    for n in (1,32):
        for m in MODES:
            a=[x[r,n,m] for r in range(1,7)];print(n,m,'warm',round(median(v['WARM_TOTAL_NS'] for v in a)/1e6,3),'sustain',round(median(v['SUSTAIN_TOTAL_NS'] for v in a)/1e6,3),'sectors',median(v['SUSTAIN_WRITE_SECTORS'] for v in a),'writeio',median(v['SUSTAIN_WRITE_IOS'] for v in a),'omitted',median(v['MERGED_OMITTED'] for v in a))
        for c,b in (('borrow','merge'),('borrow','native'),('mixborrow','mixmerge'),('mixborrow','mixnative')):
            for f in ('WARM_TOTAL_NS','SUSTAIN_TOTAL_NS'):
                v=[x[r,n,c][f]/x[r,n,b][f] for r in range(1,7)];print(n,c,b,f,'paired median=',round(median(v),3),'range=',[round(min(v),3),round(max(v),3)],'faster=',sum(y<1 for y in v),'/6')
    print('All aligned borrow counters exact, fewer allocations/memcpy but no robust elapsed-time benefit; durable native parity not reached. Different native pre-ACK crash guarantee; all outliers retained.')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('matrix',type=Path);p.add_argument('log',type=Path);p.add_argument('seed',type=Path);a=p.parse_args();review(a.matrix,a.log,a.seed)
