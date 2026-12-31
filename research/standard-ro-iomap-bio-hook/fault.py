#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual backend read EIO OR scratch pre-submit mismatch; no lower write authority."""
import hashlib,sys
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-ro-iomap';p=P/'fault.py';g=P/'fault_guest.c';raw=p.read_bytes();guest=g.read_bytes();poison='--poison' in sys.argv
if poison:sys.argv.remove('--poison')
assert hashlib.sha256(raw).hexdigest()=='30403d995cc32a6e0b7397d443297257725982ffe87867824c1c1f919dd92c2e';assert hashlib.sha256(guest).hexdigest()=='917d5cd47586c0a51b086b0c2bd4807a17b273ff0ceeaa273032e1c95d5f31ec'
s=guest.decode();old='"DIRECT_COHORT ","DIRECT_RO_MOUNT ","RO_IOMAP "';assert s.count(old)==1;s=s.replace(old,old+',"RO_IOMAP_BIO "');t=raw.decode()
def sub(a,b):
 global t
 assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
def csub(a,b):
 global s
 assert s.count(a)==1,(a[:120],s.count(a));s=s.replace(a,b)
sub("(H/'fault_guest.c').read_text()",'src')
if poison:
 csub('error==EIO,"actual target read completion EIO"','error==EUCLEAN,"scratch pre-submit mismatch rejection"')
 csub('struct io mid=used();errno=0;', 'struct io mid=used();ck(mid.rd==pre.rd&&mid.wr==pre.wr&&mid.fl==pre.fl,"scratch mismatch sent no lower BIO");errno=0;')
 start=' char *ioerr=strstr(msgs,"I/O error, dev vda");';i=s.index(start);j=s.index('\n const char *tags[]',i);s=s[:i]+' ck(strstr(msgs,"I/O error, dev vda")==NULL,"no actual backend vda error from scratch refusal");'+s[j:]
 sub('file=blkdebug:{cfg}:{im},format=raw,cache=none,readonly=on','file={im},format=raw,cache=none,readonly=on')
 sub("and f'RO_IOMAP_BACKEND I/O error, dev vda, sector {sector}' in log","and 'RO_IOMAP_BACKEND' not in log")
 sub("fault['read_errno']==fault['next_errno']==5 and fault['next_sectors']", "fault['read_errno']==117 and fault['next_errno']==5 and fault['read_sectors']==0 and fault['next_sectors']")
 hookdict='dict(submitted=1,pages=1,callbacks=1,errors=0,rejected=1,protocol=1,post=2,user_partial=0,cancelled=0,wait_anomaly=0)'
else:hookdict='dict(submitted=2,pages=2,callbacks=2,errors=1,rejected=0,protocol=0,post=2,user_partial=0,cancelled=0,wait_anomaly=0)'
sub("   cc=fields(log,'DIRECT_COHORT');", "   hook={k:int(v)for k,v in fields(log,'RO_IOMAP_BIO').items()};assert hook=="+hookdict+",hook\n   cc=fields(log,'DIRECT_COHORT');")
sub('fault=fault,direct=zc,cohort=cc,',f'fault=fault,direct=zc,hook=hook,scratch_mismatch={poison!r},cohort=cc,')
sub("'RO_IOMAP_FAULT_ROW '","'RO_IOMAP_HOOK_FAULT_ROW '");sub("f'RO_IOMAP_FAULT_PASS rows={nr}'","f'RO_IOMAP_HOOK_FAULT_PASS rows={nr}'")
exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':__name__,'src':s})
