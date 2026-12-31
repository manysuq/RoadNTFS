#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Deterministic actual concurrent RO EIO and cancellation before lower submit."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-ro-iomap';p=P/'fault.py';raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()=='30403d995cc32a6e0b7397d443297257725982ffe87867824c1c1f919dd92c2e';t=raw.decode();src=(H/'guest.c').read_text()
def sub(a,b):
 global t
 assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub("z=Path(tmp);native=sm.stock_init(z);exe=sm.cc(z,'fault-guest',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\\n'+(H/'fault_guest.c').read_text());nr=0", "z=Path(tmp);native=sm.stock_init(z);source=z/'revoke.c';binary=z/'revoke';source.write_text((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\\n'+src);subprocess.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',str(source),'-o',str(binary)],check=True);exe=binary.read_bytes();nr=0")
sub("fields(log,'RO_IOMAP_FAULT')","fields(log,'RO_IOMAP_REVOKE_RESULT')")
sub("fault['read_errno']==fault['next_errno']==5 and fault['next_sectors']==fault['written_sectors']==fault['flushes']==0", "fault['read_errno']==fault['next_errno']==5 and fault['delayed_errno']in(5,117) and fault['read_sectors']==8 and fault['next_sectors']==fault['written_sectors']==fault['flushes']==0")
sub("zc==dict(calls=3,pages=2,maps=2,errors=1,declined=1,completed=1,bytes=B)","zc==dict(calls=4,pages=3,maps=3,errors=2,declined=1,completed=1,bytes=B)")
sub("   cc=fields(log,'DIRECT_COHORT');", "   hook={k:int(v)for k,v in fields(log,'RO_IOMAP_BIO').items()};assert hook==dict(submitted=2,pages=2,callbacks=2,errors=1,rejected=0,protocol=0,post=3,user_partial=0,cancelled=1,wait_anomaly=0),hook\n   assert int(fields(log,'RO_IOMAP_REVOKE_WAIT')['file_offset'])==1501*B\n   cc=fields(log,'DIRECT_COHORT');")
sub('fault=fault,direct=zc,cohort=cc,','fault=fault,direct=zc,hook=hook,cohort=cc,')
sub("'RO_IOMAP_FAULT_ROW '","'RO_IOMAP_REVOKE_ROW '");sub("f'RO_IOMAP_FAULT_PASS rows={nr}'","f'RO_IOMAP_REVOKE_PASS rows={nr}'")
exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':__name__,'src':src})
