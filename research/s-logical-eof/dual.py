#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary simultaneous mounted pair: mount-local aligned vs partial EOF."""
from pathlib import Path
import tempfile,hashlib,os,subprocess as sp,fcntl,re,json
import unified as gate
import tail_exact
from geometry_positive import stock_init,cc
fw=gate.fw;rg=fw.rg;nt=fw.nt;B=4096
def run(module):
    assert os.geteuid()!=0 and module.is_file()and not module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);vs,rs=rg.payload();ko=module.read_bytes()
    with tempfile.TemporaryDirectory(prefix='rntfs-local-mixed-native-')as tmp:
        z=Path(tmp);pins=[];fixtures=[];initial=[];jobs=[];sizes=[];bitmaps=[]
        for shape,(n,q,tail)in enumerate([(1537,47,0),(4099,83,777)]):
            t=z/str(shape);t.mkdir();a=(n-1)*B+(tail or B);b=(q-1)*B+(tail or B)
            v=(vs[0]*2)[:a];r=rs[:b];f=gate.prep(t,bool(shape),[v]*3,r,shape);img=f['image']
            assert img.is_file()and not img.is_symlink()and img.stat().st_nlink==1 and img.stat().st_size==128*1024*1024 and img.parent==t
            cut=f['origins'][0][1][0]*B;edge=a-(tail or B)
            jobs.append([[(edge-17,17+(tail or B))],[(cut-3,13)],[(a-1,1),(edge,1)],[(edge-2*B+33,2*B-33+(tail or B))],[(a-3,3)],[(cut+7,17),(a-5,5)]])
            sizes.append((a,b));pins.append(f['regpin']);initial.append(v);fixtures.append((f,img.read_bytes()));bitmaps.append(nt.cli('ntfscat',str(img),'/$Bitmap'))
        assert pins[0]!=pins[1]
        literal='{'+','.join('{'+','.join('{'+','.join('{'+str(a)+','+str(b)+'}'for a,b in g)+'}' for g in j)+'}'for j in jobs)+'}'
        body=(Path(__file__).parent/'dual.c').read_text().replace('LENGTHS',','.join(str(a)for a,b in sizes)).replace('JOBS',literal)
        source=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+body
        exe=cc(z,'mixed',source)
        entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('a',0o40755,b'',0,0),('b',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,b''.join(reversed(pins)),0,0),('init',0o100755,exe,0,0)]
        entries.extend((f'expected-{i}',0o100400,v,0,0)for i,v in enumerate(initial))
        init=z/'dual.gz';init.write_bytes(rg.typed.newc(entries))
        cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','768','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot']
        for key,flag in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
            if key in os.environ:cmd += [flag,os.environ[key]]
        cmd+=['-kernel',k/'vmlinuz','-initrd',init,'-append','console=ttyS0 rdinit=/init panic=3 loglevel=7']
        for i,(f,seed) in enumerate(fixtures):cmd+=['-drive',f'if=none,id=rd{i},file={f["image"]},format=raw,cache=none','-device',f'virtio-blk-pci,drive=rd{i},logical_block_size=512,physical_block_size=4096']
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
            fcntl.flock(lk,fcntl.LOCK_EX);p=sp.run(cmd,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=240)
            log=p.stdout.decode(errors='replace');print(log[-3000:],flush=True)
            assert p.returncode==0 and 'MIXED_DUAL_PASS' in log and '=FAIL'not in log
            assert log.count('NATIVE_ENROLLMENT_LOOKUP ino=')==8 and len(re.findall(r'MIXED_ACK [01] [0-5]',log))==12
            native=stock_init(z);proof=[];count=0
            for i,((f,seed),(a,b)) in enumerate(zip(fixtures,sizes)):
                mm={int(r):(int(s)+11644473600)*10**7+int(ns)//100 for o,r,s,ns in re.findall(r'MIXED_MARK ([01]) (\d+) (\d+) (\d+)',log)if int(o)==i}
                assert list(mm)==list(range(1,9))and list(mm.values())==sorted(mm.values(),reverse=True)
                truth,target,scratch,windows,ckpt=tail_exact.snapshot(f,seed,a,b,jobs[i],mm,wire=gate.wire)
                img=f['image'];raw=img.read_bytes()
                if raw!=truth:
                    off=next(j for j,(x,y)in enumerate(zip(raw,truth))if x!=y);raise AssertionError(('physical expected',i,off))
                for name,val in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmaps[i])]:
                    assert nt.cli('ntfscat',str(img),'/'+name)==val
                rd=rg.typed.native_init(z/str(i),k,native,[target,scratch]);rg.base.runvm(k,img,rd,readonly=True);assert img.read_bytes()==truth
                count+=len(windows);proof.append(dict(logical_bytes=[a,b],pin=pins[i].hex(),origin=f['origins'],decision_pages=windows,checkpoint_epochs=ckpt,clocks=mm,whole_image_sha256=hashlib.sha256(truth).hexdigest()))
            assert log.count('RANGE_DATA pages=')==count
        print('MIXED_DUAL_NATIVE '+json.dumps(dict(cases=proof,module_sha256=hashlib.sha256(ko).hexdigest(),pwrite=16,fsync=12,root_lookups=8,peers_interleaved=True,full_images_exact=True)),flush=True)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True);run(p.parse_args().s_module)
