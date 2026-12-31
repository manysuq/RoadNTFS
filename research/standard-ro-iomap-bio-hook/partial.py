#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Prove actual first parent completion before a later extent's GUP EFAULT."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;p=H/'test.py';raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()=='e333b63080eb98b28d82e3f525d387f22d4c46b777096d4b3af39cefd050305d';t=raw.decode()
old='   puts("RO_IOMAP_NEGATIVE=PASS");';new='''   uint64_t po=0;int pf=open("/partial-offset",O_RDONLY);ck(pf>=0&&read(pf,&po,sizeof(po))==sizeof(po)&&!close(pf),"independent extent boundary");
   ck(po%B==0&&po+2*B<=FULL,"boundary range");
   unsigned char *two=mmap(NULL,2*B,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);ck(two!=MAP_FAILED,"two pages");
   memset(two,0,2*B);ck(!mprotect(two+B,B,PROT_NONE),"fault second page");
   struct io pp=used();errno=0;reject(pread(f,two,2*B,(off_t)po),EFAULT,"fault after first mapped extent BIO");struct io zz=used();
   ck(zz.rd-pp.rd==B/512&&zz.wr==pp.wr&&zz.fl==pp.fl,"exact first BIO completed before later GUP fault");
   ck(!memcmp(two,expected+po,B),"first submitted page bytes match");ck(!munmap(two,2*B),"release partial user destination");
   printf("RO_IOMAP_PARTIAL_FAULT offset=%llu sectors=%llu errno=%d\\n",(unsigned long long)po,zz.rd-pp.rd,EFAULT);
   puts("RO_IOMAP_NEGATIVE=PASS");'''
anchor='t=raw.decode()';assert t.count(anchor)==1;t=t.replace(anchor,f'assert s.count({old!r})==1;s=s.replace({old!r},{new!r})\n'+anchor)
anchor="exec(compile(t,str(p),'exec')";assert t.count(anchor)==1
extra='''sub("     for flag,yes in [('random',workload=='random'),('buffered',mode=='road-buffered'),('negative',a.negative)]:", """     if a.negative:
      runs=before[0][0];boundaries=[(r1[0]+r1[2]-1)*B for r1,r2 in zip(runs,runs[1:]) if r1[0]+r1[2]==r2[0] and r1[1]+r1[2]!=r2[1]];assert boundaries,runs
      fault_offset=boundaries[0];entries.append(('partial-offset',0o100400,int(fault_offset).to_bytes(8,'little'),0,0))
     for flag,yes in [('random',workload=='random'),('buffered',mode=='road-buffered'),('negative',a.negative)]:""")
sub("zc['errors']==1 and zc['declined']==5 and zc['pages']==(wantbytes*2+4*B)//B", "zc['errors']==2 and zc['declined']==5 and zc['pages']==(wantbytes*2+6*B)//B")
sub("hook['pages']==zc['pages']-1 and hook['post']==zc['completed']+zc['errors'] and hook['user_partial']==1", "hook['pages']==zc['pages']-2 and hook['post']==zc['completed']+zc['errors'] and hook['user_partial']==2")
sub('row.update(cohort=cc,direct=zc,negatives=a.negative,hook=hook)',"""row.update(cohort=cc,direct=zc,negatives=a.negative,hook=hook)
       if a.negative:
        part={k:int(v)for k,v in fields(log,'RO_IOMAP_PARTIAL_FAULT').items()};assert part==dict(offset=fault_offset,sectors=B//512,errno=14),part;row['partial_fault']=part""")
sub("'RO_IOMAP_HOOK_ROW '","'RO_IOMAP_HOOK_PARTIAL_ROW '");sub("f'RO_IOMAP_HOOK_PASS rows={nr}'","f'RO_IOMAP_HOOK_PARTIAL_PASS rows={nr}'")
'''
t=t.replace(anchor,extra+anchor);exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':__name__})
