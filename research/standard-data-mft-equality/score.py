#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Summarize only complete matched non-shadow writer cohorts."""
import json
from pathlib import Path
from statistics import median
H=Path(__file__).resolve().parent
def ms(n):return n/1e6
def score(data):
    all_rows=[r for group in ('g1','g4')for r in data[group]]
    assert len(all_rows)==36
    print('| Group | MFT | Arm | Warm ms | MiB/s | pwrite ms | fsync ms | Drain ms | Guest CPU ms | Census ms | Mount ms |')
    print('|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|')
    paired=[]
    for g in (1,4):
        assert len(data[f'g{g}'])==18
        for density in ('sparse','dense'):
            r=[x for x in data[f'g{g}'] if x['case']==density]
            assert len(r)==9
            for trial in (1,2,3):
                triple=[x for x in r if x['trial']==trial]
                assert len(triple)==3 and {x['mode']for x in triple}=={'standard','candidate','ntfs3'}
                assert [x['mode']for x in triple]==triple[0]['order']
                assert len({x['seed_sha256']for x in triple})==len({x['guest_sha256']for x in triple})==1
                a,b,c=(next(x for x in triple if x['mode']==m)for m in ('standard','candidate','ntfs3'))
                assert a['module_sha256']==b['module_sha256']
                for x in triple:
                    assert x['native_readonly'] and x['fsync_group']==g
                    assert x['source_bytes']==1<<20 and x['acknowledged_groups']==64//g
                    assert len(x['pwrite_ns'])==64 and len(x['fsync_ns'])==64//g
                for x in (a,b):
                    assert x['exact_image'] and x['standard_reopen'] and not x['counters']['errors']
                    assert x['warm_flush']==x['counters']['batches']>=64//g and x['warm_write_sectors']==2048
                    assert x['mft_equality']['shadow']==x['mft_equality']['independent']==x['mft_equality']['negative']==0
                    assert x['validation']['calls']==x['validation']['hits']==x['counters']['batches']
                assert a['validation']['bytes']==b['validation']['bytes']
                assert a['control']['bytes']==b['control']['bytes']
                assert a['mft_equality']['enabled']==0 and b['mft_equality']['enabled']==1
                assert b['mft_equality']['blocks']==b['validation']['native_blocks']==b['mft_equality']['fast']+b['mft_equality']['fallback']
                paired.append((g,density,trial,b['warm_ns']<a['warm_ns'],b['warm_ns']<c['warm_ns'],b['validation']['census_ns']<a['validation']['census_ns']))
            for mode in ('standard','candidate','ntfs3'):
                xs=[x for x in r if x['mode']==mode]
                assert len(xs)==3
                warm=median(x['warm_ns']for x in xs)
                vals=[ms(warm),1e9/warm,ms(median(sum(x['pwrite_ns'])for x in xs)),
                      ms(median(sum(x['fsync_ns'])for x in xs)),ms(median(x['drain_ns']for x in xs)),
                      ms(median(x['cpu']['warm_ns']for x in xs))]
                census='—' if mode=='ntfs3'else f"{ms(median(x['validation']['census_ns']for x in xs)):.2f}"
                print(f"| {g} | {density} | {mode} | "+' | '.join(f'{v:.2f}'for v in vals)+f" | {census} | {ms(median(x['mount_ns']for x in xs)):.2f} |")
    print()
    for g in (1,4):
        for density in ('sparse','dense'):
            cohort=[p for p in paired if p[:2]==(g,density)]
            print(f"g{g} {density}: compiled warm wins vs baseline {sum(p[3]for p in cohort)}/3, vs stock {sum(p[4]for p in cohort)}/3; exact census time wins {sum(p[5]for p in cohort)}/3")
    print(f"Total compiled paired warm wins vs baseline {sum(p[3]for p in paired)}/12; vs stock {sum(p[4]for p in paired)}/12; exact census time wins {sum(p[5]for p in paired)}/12.")

if __name__=='__main__':
    score(json.loads((H/'results.json').read_text()))
