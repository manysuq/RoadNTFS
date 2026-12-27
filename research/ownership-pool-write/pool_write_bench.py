#!/usr/bin/env python3
"""Compare durable, ordinary 16×8 KiB work on identically prepared, fresh
regular images. Every case verifies its own exact reserve state, total DATA and
bitmap. No native driver is asked to implement RoadNTFS private certificates."""
from pathlib import Path
import tempfile,os,fcntl
import pool_write_gate as pg
import range_bench as base
rg=pg.rg;nt=rg.nt;B=rg.B;K=64
def gen(t,split,v,res):return pg.generate(t,split,v,res[:K*B])
def confirm(img,native,f,original,res):
    spare=bytearray(res[:K*B])
    if not native:
        slots=[None]*K;user=bytearray(original)
        for e in range(16):
            prior=slots[:];avail=iter(j for j,x in enumerate(prior) if x is None)
            for k,v in enumerate((17+e%4,3000+e%4)):
                if v in prior:j=prior.index(v);slots[j]=None
                else:j=next(avail);slots[j]=v
                spare[j*B:j*B+B]=user[v*B:v*B+B]
                user[v*B:v*B+B]=bytes((e*61+k*37+i*11)%256 for i in range(B))
    assert nt.cli('ntfscat',str(img),'/lab-reserved.bin')==spare
def main():
    old=base.HERE
    with tempfile.TemporaryDirectory() as name:
        t=Path(name);s=(old/'range_bench_init.c').read_text()
        s=pg.R(s,' ck(!mount("/dev/vda"', ' struct io boot=used();uint64_t begin=ns();\n ck(!mount("/dev/vda"')
        s=pg.R(s,'total_flushes=%llu\\n",', 'total_flushes=%llu mount_open_ns=%llu mount_open_rd=%llu mount_to_drain_ns=%llu\\n",')
        s=pg.R(s,'z.wr-p.wr,z.fl-p.fl);','z.wr-p.wr,z.fl-p.fl,(unsigned long long)(start-begin),p.rd-boot.rd,(unsigned long long)(end-begin));')
        (t/'range_bench_init.c').write_text(s);base.HERE=t
        try:
            with open(os.environ['POOL_TIMING_LOCK'],'a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX);base.bench(3,generator=gen,builder=pg.instrument,check_native_files=confirm)
        finally:base.HERE=old
if __name__=='__main__':main()
