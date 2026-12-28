#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary concurrent full-page overwrites; each clean remount checks wire CRC."""
from pathlib import Path
import tempfile,sys,os,re,hashlib,fcntl,json,subprocess as sp
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'s-wide-epoch'))
import wide
import stamped_stream as st
fw=st.fw;rg=fw.rg;nt=fw.nt;B=4096;R=2048;TAGS=12
def page(tag,v):
    return bytes((tag*53+(v&255)*(1+(i&31))+(v>>8)*47+i*11+(i>>8)*23)&255 for i in range(B))
def run(ko,shape):
    assert os.geteuid()!=0 and ko.is_file()and not ko.is_symlink()
    kernel=Path(os.environ['RK_SWAP_MODULES']);v,res=rg.payload();res=res[:R*B]
    with tempfile.TemporaryDirectory(prefix='rntfs-s-borrow-normal-')as tmp:
        z=Path(tmp);t=z/'media';t.mkdir();f=wide.prep(t,bool(shape),v,res,shape,comparison_arena=True);img=f['image']
        before=img.read_bytes();old=st.native_records(before,f['ids'])
        bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        neighbors={n:nt.cli('ntfscat',str(img),'/'+n)for n in ('fragment-anchor-A','fragment-anchor-B','fragment-anchor-C','alias-probe.bin')}
        src=z/'pid.c';src.write_text((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+(D/'concurrent.c').read_text())
        exe=z/'pid';sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror',str(src),'-o',str(exe)],check=True)
        def init(name,binary,expected=None):
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,binary,0,0),('rust_ntfs.ko',0o100400,ko.read_bytes(),0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
            if expected is not None:entries.append(('target-expected',0o100444,expected,0,0))
            out=z/(name+'.gz');out.write_bytes(rg.typed.newc(entries));return out
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
            fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(kernel,img,init('main',exe.read_bytes()))
        rounds=[tuple(map(int,x))for x in re.findall(r'(?m)^BORROW_RANGE (\d+) (\d+)',log)]
        waits=re.search(r'(?m)^BORROW_WAITS (\d+)',log);assert rounds and waits
        # The user writeback worker is intentionally unscheduled. Reconstruct
        # exact native physical ownership from the actual committed windows;
        # every old spare page must be an entire legitimate version for the
        # last logical VCN ever published there. No torn or cross-VCN data.
        n=len(v[0])//B
        T=st.flatten(f['origins'][0]);Q=st.flatten(f['origins'][1])
        originals={p:v[0][i*B:(i+1)*B]for i,p in enumerate(T)}
        originals.update({p:res[i*B:(i+1)*B]for i,p in enumerate(Q)})
        assigned={}
        for start,count in rounds:
            assert ((0<=start<start+count<=R)or (start,count)==(3000,1))and 0<count<=R
            for i,p in enumerate(Q[:count]):assigned[p]=start+i
            T[start:start+count],Q[:count]=Q[:count],T[start:start+count]
        partial=bytearray(v[0][3000*B:3001*B]);partial[53:53+137]=bytes([0x73])*137;partial1=bytes(partial)
        partial[87:87+211]=bytes([0xa6])*211;partial2=bytes(partial)
        target=bytearray(b''.join(page(TAGS,i)for i in range(R))+v[0][R*B:])
        target[3000*B:3001*B]=partial2;target=bytes(target)
        scratch=nt.cli('ntfscat',str(img),'/lab-reserved.bin')
        assert len(scratch)==R*B
        for i,p in enumerate(Q):
            data=scratch[i*B:(i+1)*B]
            if p not in assigned:assert data==originals[p],(i,p)
            elif assigned[p]==3000:assert data in (partial1,partial2),(i,p)
            else:assert any(data==page(j,assigned[p])for j in range(1,TAGS+1)),(i,p,assigned[p])
        assert nt.cli('ntfscat',str(img),'/stream.bin')==target
        assert nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
        for name,data in neighbors.items():assert nt.cli('ntfscat',str(img),'/'+name)==data
        raw=img.read_bytes();now=st.native_records(raw,f['ids'])
        assert [x[0]for x in now]==[st.compact(x)for x in (T,Q)]
        q=list(map(int,re.search(r'LIVE_SI (\d+) (\d+) (\d+) (\d+)',log).groups()))
        clocks=(st.ticks(q[:2]),st.ticks(q[2:]));assert now[0][1][1:3]==clocks
        assert now[0][1][0]==old[0][1][0] and now[0][1][3]==old[0][1][3] and now[1][1]==old[1][1]
        source=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text()
        source=source.replace('#include <errno.h>','#include <errno.h>\n#include <stdint.h>')
        source=source.replace('st.st_size==16777216&&','st.st_size>0&&').replace('for(int j=0;j<256;j++){','for(off_t j=0;j<st.st_size;j+=sizeof(a)){')
        anchor='  check(!umount("/mnt"),"native readonly unmount");'
        clock=f'  struct stat s;check(!stat("/mnt/stream.bin",&s)&&((uint64_t)s.st_mtim.tv_sec+11644473600ULL)*10000000ULL+s.st_mtim.tv_nsec/100=={clocks[0]}ULL&&((uint64_t)s.st_ctim.tv_sec+11644473600ULL)*10000000ULL+s.st_ctim.tv_nsec/100=={clocks[1]}ULL,"native clocks");\n'
        source=source.replace(anchor,clock+anchor)
        native=st.cc(z,'stock-check',source);rn=rg.typed.native_init(z,kernel,native,[target,scratch])
        reader=source.replace('  module("/nls_utf8.ko");module("/ntfs3.ko");','  module("/rust_ntfs.ko");')
        reader=reader.replace('mount("/dev/vda","/mnt","ntfs3",MS_RDONLY|MS_NOSUID|MS_NODEV,"iocharset=utf8")','mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite")')
        reader=reader.replace('same("/mnt/lab-reserved.bin","/scratch-expected");','').replace('SWAP_NTFS3_READONLY=','SWAP_GUEST=')
        normal=st.cc(z,'road-check',reader)
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
            fcntl.flock(lk,fcntl.LOCK_EX)
            rg.base.runvm(kernel,img,rn,readonly=True);assert img.read_bytes()==raw
            rg.base.runvm(kernel,img,init('road',normal,target));assert img.read_bytes()==raw
        print('BORROW_CONCURRENT '+json.dumps(dict(shape=shape,wait_count=int(waits[1]),actual_ranges=rounds,pwrite_calls=770,fsync_calls=8,sync_file_range_calls=6,full_target_sha256=hashlib.sha256(target).hexdigest(),validated_native_reserve_sha256=hashlib.sha256(scratch).hexdigest(),native_clocks=clocks,unchanged_clean_bytes=len(raw),raw_sha256=hashlib.sha256(raw).hexdigest(),ko_sha256=hashlib.sha256(ko.read_bytes()).hexdigest())),flush=True)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True);p.add_argument('--fragment-profile',type=int,choices=(0,1),default=1);a=p.parse_args();run(a.s_module,a.fragment_profile)
