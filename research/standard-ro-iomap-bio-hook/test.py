#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual RO iomap parent-BIO observation, same native proof and source wrappers."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-ro-iomap';p=P/'test.py';g=P/'guest.c';raw=p.read_bytes();guest=g.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='4bede36d5011800b6c452141cecd6d75ddb795ca775c42d050bb10014833d7af'
assert hashlib.sha256(guest).hexdigest()=='35b80f317bdfe0d74495b1afabd3bf78718896024ad63f28327fb24e6747433c'
s=guest.decode();old='"DIRECT_COHORT ","DIRECT_RO_MOUNT ","RO_IOMAP "';assert s.count(old)==1;s=s.replace(old,old+',"RO_IOMAP_BIO "')
t=raw.decode()
def sub(a,b):
 global t
 assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub("(H/'guest.c').read_text()",'src')
sub("assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink() and a.trials>0 and (not a.negative or a.mode==['road-direct'])","assert os.geteuid()!=0 and a.module.is_file() and not a.module.is_symlink() and a.trials>0 and 'ntfs3-direct' not in a.mode and (not a.negative or a.mode==['road-direct'])")
sub('row.update(cohort=cc,direct=zc,negatives=a.negative)', '''hook={k:int(v)for k,v in fields(log,'RO_IOMAP_BIO').items()};assert hook['submitted']==hook['callbacks'] and hook['errors']==hook['rejected']==hook['protocol']==hook['cancelled']==hook['wait_anomaly']==0,hook
       if mode=='road-buffered':assert all(v==0 for v in hook.values()),hook
       elif a.negative:assert hook['pages']==zc['pages']-1 and hook['post']==zc['completed']+zc['errors'] and hook['user_partial']==1 and hook['submitted']<=hook['pages'],hook
       else:assert hook['pages']==zc['pages'] and zc['maps']<=hook['submitted']<=hook['pages'] and hook['post']==zc['completed'] and hook['user_partial']==0,hook
       row.update(cohort=cc,direct=zc,negatives=a.negative,hook=hook)''')
sub("'RO_IOMAP_ROW '","'RO_IOMAP_HOOK_ROW '");sub("f'RO_IOMAP_PASS rows={nr}'","f'RO_IOMAP_HOOK_PASS rows={nr}'")
exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':__name__,'src':s})
