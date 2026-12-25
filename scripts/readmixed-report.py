#!/usr/bin/env python3
"""Aggregate raw guest logs, not duplicated runner output."""
import collections,pathlib,statistics,sys

def median(rows,key):return statistics.median(float(r[key]) for r in rows)

def main(paths):
    allrows=collections.defaultdict(list);boots=[]
    for path in paths:
        boot=collections.defaultdict(list);keys=set();sums=collections.defaultdict(set)
        for line in pathlib.Path(path).read_text().splitlines():
            if not line.startswith('MIXEDBENCH '):continue
            t=dict(x.split('=',1) for x in line.split()[1:])
            key=(t['mode'],t['cache'],t['threads'],t['driver'])
            rep=(key,t['rep']);assert rep not in keys;keys.add(rep)
            boot[key].append(t);allrows[key].append(t)
            sums[t['mode'],t['rep']].add((t['files'],t['bytes'],t['sum']))
        assert len(keys)==216 and len(boot)==36 and all(len(r)==6 for r in boot.values())
        assert len(sums)==18 and all(len(s)==1 for s in sums.values())
        boots.append(boot)
    modes={'0':'tree/stat','1':'stream all','2':'random mixed'}
    print('workload cache threads | old ms | new ms | ntfs3 ms | old/new | ntfs3/new | sectors old/new/ntfs3 | per-boot old/new')
    for m in '012':
        for c in ('cold','warm'):
            for n in ('1','4'):
                key=m,c,n
                old,new,native=(median(allrows[key+(d,)],'ms') for d in ('baseline','rustntfs','ntfs3'))
                secs='/'.join(str(int(median(allrows[key+(d,)],'sectors'))) for d in ('baseline','rustntfs','ntfs3'))
                per='/'.join(f"{median(b[key+('baseline',)],'ms')/median(b[key+('rustntfs',)],'ms'):.3f}" for b in boots)
                print(f'{modes[m]} {c} {n} | {old:.3f} | {new:.3f} | {native:.3f} | {old/new:.3f} | {native/new:.3f} | {secs} | {per}')
    print(f'{sum(map(len,allrows.values()))} valid matched timing rows, {len(boots)} separate boots.')
if __name__=='__main__':main(sys.argv[1:])
