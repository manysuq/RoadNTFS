#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual group flush succeeds, private post-fence comparison refuses.
Same synthetic raw/native oracle; no false ACK."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-direct-group-kernel';p=P/'test.py';g=P/'guest.c'
raw=p.read_bytes();guest=g.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='9d868207983d297338b2012b29558dd786ac7207dc80bacea8af2689c369ca9f'
assert hashlib.sha256(guest).hexdigest()=='40e9fed1db3dc488ca67a33197f502e1e282425e8010b220c1206e7ed4405f64'
s=guest.decode()
old='''  accept(f,1200,1,0x39);memset(data,0x6a,B);struct io a=used();
  reject(pwrite(f,data,B,1500*B),EUCLEAN,"scratch live FILE identity mismatch");check_nowrites(a,"scratch zero lower submit");terminal(f);'''
new='''  accept(f,1200,1,0x39);fence(f,0);
  accept(f,64,1,0x9d);accept(f,1500,1,0x6a);struct io a=used();
  reject(fsync(f),EUCLEAN,"scratch post-fence expected mismatch");struct io b=used();
  ck(b.wr==a.wr&&b.fl-a.fl==1,"actual second successful flush despite postproof refusal");
  terminal(f);'''
assert s.count(old)==1;s=s.replace(old,new)
old='"DIRECT_G1_FAIL ","I/O error"';assert s.count(old)==1;s=s.replace(old,old+',"DIRECT_GROUP_FENCE_SCRATCH "')
t=raw.decode()
def sub(a,b):
 global t
 assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub("z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1';subprocess.run","z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1';guest_path=z/'scratch_guest.c';guest_path.write_text(guest_src);subprocess.run")
sub("str(H/'guest.c')","str(guest_path)")
sub("if mode=='poison':return (1,0,1,0,1,1,1,1,1,1,1,0,0,0,1,2,3,2,2,0,0,1,1,0,0,0,0,0,0,0)","if mode=='poison':return (3,1,2,1,2,3,2,2,2,2,2,2,1,0,6,4,10,10,10,3,4,3,3,0,0,0,2,2,0,0)")
sub("if mode=='poison':changed={1200:0x39}","if mode=='poison':changed={1200:0x39,64:0x9d,1500:0x6a}")
sub("(la,ls,lp,int(mode=='poison'),int(mode=='poison'))", "(la,ls,lp,0,0)")
sub("if mode=='partial':assert F(log,'DIRECT_GROUP_PARTIAL')", "if mode=='poison':assert F(log,'DIRECT_GROUP_FENCE_SCRATCH')==dict(page=1500,serial=2)\n     if mode=='partial':assert F(log,'DIRECT_GROUP_PARTIAL')")
sub("'DIRECT_GROUP_ROW '","'DIRECT_GROUP_FENCE_NEGATIVE_ROW '")
sub("'DIRECT_GROUP_PASS'","'DIRECT_GROUP_FENCE_NEGATIVE_PASS'")
exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':__name__,'guest_src':s})
