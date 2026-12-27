#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Alternating, matched positive-case measurements, only disposable synthetic images."""
import os, random, re, shutil, statistics, subprocess as sp, tempfile
from pathlib import Path
import group_gate as a
t=a.t;g=a.g;N=a.N;H=a.H

def run():
    assert __debug__ and os.geteuid()!=0
    k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    values=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    reserved=random.Random(93).randbytes(N);expected=bytearray(values[0])
    for n in range(16):
        pos=(64+16*n)*4096
        expected[pos:pos+16384]=bytes((61*n+17*j+j//4096+3)%256 for j in range(16384))
    with tempfile.TemporaryDirectory(prefix='rntfs-fx-perf-') as name:
        z=Path(name);src=z/'src';pid=z/'pid'
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',H/'bench_init.c','-o',pid],check=True)
        f=t.generate(z,True,values,reserved);seed=f['image'];t.write_at(seed,f['ranges'][2],a.initmark(f)*2)
        a.instrument(src,f);ko=g.build(src,k)
        def module(rel):return sp.run(['zstd','-dc',k/'kernel'/rel],check=True,capture_output=True).stdout
        common=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),
                ('init',0o100755,pid.read_bytes(),0,0),('expected',0o100400,values[0],0,0)]
        init={}
        for driver,mods in [('roadntfs',[('rust_ntfs.ko',ko)]),('ntfs3',[('nls_utf8.ko',module('fs/nls/nls_utf8.ko.zst')),('ntfs3.ko',module('fs/ntfs3/ntfs3.ko.zst'))])]:
            rd=z/f'{driver}.cpio.gz';rd.write_bytes(t.newc(common+[(n,0o100400,b,0,0) for n,b in mods]));init[driver]=rd
        pairs=[];rows=[]
        for i in range(3):
            pair={}
            for d in (('roadntfs','ntfs3') if i%2==0 else ('ntfs3','roadntfs')):
                img=z/f'{d}-{i}.img';shutil.copyfile(seed,img);log=g.runvm(k,img,init[d])
                p=[m for m in log.splitlines() if 'RANGE_BENCH driver=' in m]
                assert len(p)==1;v=dict(re.findall(r'(\w+)=(\w+)',p[0]));assert v['driver']==d and int(v['tx'])==16 and int(v['bytes'])==262144
                assert t.nt.cli('ntfscat',str(img),'/stream.bin')==expected
                assert t.nt.cli('ntfscat',str(img),'/lab-reserved.bin')==reserved
                pair[d]=int(v['drained_ns']);rows.append(v);img.unlink();print('RANGE_MATCHED',i,p[0],flush=True)
            pairs.append(pair['roadntfs']/pair['ntfs3'])
        print('RANGE_MEDIAN_PAIRED_DRAINED_RATIO',statistics.median(pairs),'ratios',pairs,flush=True)
if __name__=='__main__':run()
