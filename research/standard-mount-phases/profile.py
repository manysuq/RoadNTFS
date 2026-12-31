#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Use exact existing no-write mount admission oracle, split measured phases."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;orig=H.parent/'standard-mount-parallel'/'admission.py';raw=orig.read_bytes();assert hashlib.sha256(raw).hexdigest()=='a8a465fa0faa29e4dc0d89d811108453ca86de879b77a685db7a037c5c03d239'
guest=H/'profile_guest.c';g0=(orig.parent/'admission_guest.c').read_bytes();assert hashlib.sha256(g0).hexdigest()=='39b1d2e1d78911d5692efa603a19bc958f7183b2d334aa338c99d987ad0d0a4f'
old=b'"MOUNT_PARALLEL_TEST_FALLBACK"};';new=b'"MOUNT_PARALLEL_TEST_FALLBACK","MOUNT_FILL_PHASES ","MOUNT_STANDARD_PHASES ","MOUNT_TAIL_PHASES "};';assert g0.count(old)==1 and guest.read_bytes()==g0.replace(old,new)
s=raw.decode();old="str(H/'admission_guest.c')";assert s.count(old)==1;s=s.replace(old,repr(str(guest)));a="        row['native_readonly']=True";assert s.count(a)==1
s=s.replace(a,a+'''
        fill=orig.fields(log,'MOUNT_FILL_PHASES');std=orig.fields(log,'MOUNT_STANDARD_PHASES');tail=orig.fields(log,'MOUNT_TAIL_PHASES')
        for p in (fill,std):assert p['total_ns']>0 and p['total_ns']==sum(v for k,v in p.items()if k!='total_ns'),p
        assert fill['standard_mount_ns']>=std['total_ns']>=std['tail_ns']>=tail['total_ns'] and tail['primary_ns']==tail['controls_ns']+tail['census_ns'],(fill,std,tail)
        if mode=='serial':assert tail['total_ns']==tail['log_ns']+tail['primary_ns'],tail
        else:assert tail['log_ns']==pr['worker_ns'] and tail['primary_ns']==pr['primary_ns'],tail
        row.update(fill_phases=fill,standard_phases=std,tail_phases=tail)''')
s=s.replace('MOUNT_PARALLEL_ADMISSION_ROW ','MOUNT_PHASES_ROW ').replace('MOUNT_PARALLEL_ADMISSION_PASS','MOUNT_PHASES_PASS')
exec(compile(s,str(orig),'exec'),{'__file__':str(orig),'__name__':'__main__'})
