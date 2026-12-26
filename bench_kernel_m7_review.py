#!/usr/bin/env python3
"""Independent exact-row verification of M7 hot and mixed kernel benchmark. Read-only."""
import argparse,csv,re
from pathlib import Path
from statistics import median
from bench_kernel_review import FC,verify_logs,verify_seeds
MODES=('batch','overlap','native','mixbase','mixoverlap','mixnative')
FIELDS=FC+('SKIPPED','OVERLAP_APPENDS','OVERLAP_HOME_ACKS','OVERLAP_PREFIXES','OVERLAP_SUFFIX','OVERLAP_WAITS')
CASES={(r,l,m) for r in range(1,7) for l in (1,32) for m in MODES}
def read(p):
    out={}
    for row in csv.DictReader(p.open(newline='')):
        k=int(row['round']),int(row['runs']),row['mode'];assert k in CASES and k not in out;k1,k2,m=k
        x={c:int(row[c]) for c in FIELDS};assert min(x.values())>=0
        for phase in ('FIRST','WARM'):
            assert x[phase+'_PWRITE_NS']>0 and x[phase+'_TOTAL_NS']==sum(x[phase+'_'+c] for c in ('PWRITE_NS','FSYNC_NS','SYNCFS_NS')),k
        assert x['SUSTAIN_WRITE_NS']>0 and x['SUSTAIN_TOTAL_NS']==x['SUSTAIN_WRITE_NS']+x['DRAIN_NS'],k
        total=66 if m.startswith('mix') else 18;assert x['SKIPPED']<total
        if m not in ('overlap','mixoverlap'): assert not any(x[c] for c in FIELDS if c.startswith('OVERLAP_'))
        else:
            a,h,p,s,w=(x['OVERLAP_'+q] for q in ('APPENDS','HOME_ACKS','PREFIXES','SUFFIX','WAITS'))
            assert 0<=h<=a<=total and 0<=p<=total and 0<=s<=total,k
        if m in ('native','mixnative'): assert x['SKIPPED']==0
        out[k]=x
    assert set(out)==CASES;return out

def verify_sequence(x,log):
    s=log.read_text();seen={};paths=[];last=None
    assert 'MODULE_SHA 0d0d2684049aa7022692e7ab698175dd65048703905d41c1a1eca76f7508a115' in s
    for line in s.splitlines():
        if line.startswith('Log: '):last=Path(line[5:])
        elif line.startswith('M7_MATCHED_INDEPENDENT_VERIFIED '):
            _,r,n,m=line.split();k=int(r),int(n),m;assert k in x and k not in seen and last is not None
            assert last.parent.resolve()==log.parent.resolve() and last.name.startswith('redo-bench-'+m+'-') and last not in paths
            text=last.read_text();assert 'REDO_BENCH_GUEST=PASS' in text and 'PASS: durable clean writer unmount / final drain' in text and 'PASS: fresh stock native RO remount' in text
            assert not re.search('BUG:|WARNING: CPU:|Kernel panic|Oops:',text)
            metrics={c:int(re.search(r'^'+c+r'=(\d+)\s*$',text,re.M).group(1)) for c in FIELDS};assert metrics==x[k]
            seen[k]=last;paths.append(last);last=None
    assert set(seen)==set(x);print(f'{len(seen)}/72 chronology-bound exact distinct successful transcripts, independent verifier labels, and normal module SHA')

def show(x):
    print('runs mode first_ms warm_ms sustained+drain_ms drain_ms write_sectors flush home_ACKs')
    for n in (1,32):
        for m in MODES:
            a=[x[r,n,m] for r in range(1,7)]
            t=[median(v[c] for v in a)/1e6 for c in ('FIRST_TOTAL_NS','WARM_TOTAL_NS','SUSTAIN_TOTAL_NS','DRAIN_NS')]
            print(n,m,*(f'{v:.3f}' for v in t),*(f'{median(v[c] for v in a):.1f}' for c in ('SUSTAIN_WRITE_SECTORS','SUSTAIN_FLUSH_IOS','OVERLAP_HOME_ACKS')))
        for m,c in (('overlap','batch'),('overlap','native'),('mixoverlap','mixbase'),('mixoverlap','mixnative')):
            for k in ('WARM_TOTAL_NS','SUSTAIN_TOTAL_NS'):
                ratios=[x[r,n,m][k]/x[r,n,c][k] for r in range(1,7)];print(f'{n} {m}/{c} {k}: paired median={median(ratios):.3f}, range=[{min(ratios):.3f},{max(ratios):.3f}], faster={sum(v<1 for v in ratios)}/6')
    print('No guest disk changes here; timings include ordinary O_DSYNC + explicit fsync+syncfs, then close/unmount drain. Hot/mixed differ, native differs in pre-ACK crash contract.')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('matrix',type=Path);p.add_argument('log',type=Path);p.add_argument('seed',type=Path);a=p.parse_args()
    x=read(a.matrix); verify_sequence(x,a.log);verify_seeds(a.log.parent,a.seed);show(x)
