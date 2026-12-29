#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Matched exact validation before/after, stock context; normal synthetic images only."""
import argparse,fcntl,json,os,re,subprocess as sp,sys,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'registered-sf'))
import stock_matrix as sm
sys.path.insert(0,str(HERE.parent/'witness-profile'))
from guest_cpu import attach,collect
gate,oracle,rg,nt,B=sm.gate,sm.oracle,sm.rg,sm.nt,4096

def exact_image(seed,runs,want):
    # Independent host native mapping pairs decoded from the ORIGINAL FILE.
    # No Road decision, trace or planned LCN is an oracle input.
    assert sum(n for _,_,n in runs)*B==len(want)
    out=bytearray(seed);done=0;seen=set()
    for v,l,n in runs:
        assert v==done and l>0 and (l+n)*B<=len(seed)
        assert not seen.intersection(range(l,l+n));seen.update(range(l,l+n))
        out[l*B:(l+n)*B]=want[v*B:(v+n)*B]
        done+=n
    return bytes(out)

def run(args):
    assert os.geteuid()!=0 and args.baseline.is_file()and not args.baseline.is_symlink() and args.candidate.is_file()and not args.candidate.is_symlink() and args.trials>0
    ko=args.baseline.read_bytes();candidate=args.candidate.read_bytes();assert ko!=candidate
    k=Path(os.environ['RK_SWAP_MODULES'])
    native_modules=[(Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
    with tempfile.TemporaryDirectory(prefix='rntfs-standard-clean-')as tmp:
        z=Path(tmp);native=sm.stock_init(z)
        source=(HERE.parent/'registered-sf'/'stock_cap_guest.c').read_text()
        def sub(a,b):
            nonlocal source
            assert source.count(a)==1,(a,source.count(a));source=source.replace(a,b)
        start=source.index(' else module("/rust_ntfs.ko",');end=source.index(' int entropy=',start)
        source=source[:start]+''' else module("/rust_ntfs.ko",access("/shadow",F_OK)==0?
  "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_grouped=1 standard_log_batch=1 standard_validation_shadow=1":
  access("/candidate",F_OK)==0?
  "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_grouped=1 standard_log_batch=1":
  "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048");
'''+source[end:]
        sub('stock?"iocharset=utf8":"experimental_overwrite"','stock?"iocharset=utf8":"standard_data_only"')
        sub('stock?"ntfs3":"rustntfs"','stock?"ntfs3":"rntfsstdlab"')
        sub('int f=open("/mnt/stream.bin",O_RDWR);','if(access("/verify",F_OK)==0){ck(!umount("/mnt"),"clean verify close");puts("STANDARD_REOPEN=PASS");stop(1);return 0;}\n int f=open("/mnt/stream.bin",O_RDWR);')
        anchor='char *str=msgs;'
        sub(anchor,anchor+'''\n  if((str=strstr(str,"STANDARD_SUMMARY "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"standard summary");printf("%.*s\\n",(int)(e-str),str);}
  str=msgs;
  if((str=strstr(str,"STANDARD_VALIDATION "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"validation summary");printf("%.*s\\n",(int)(e-str),str);}
  str=msgs;''')
        prefix,source=attach((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0],source)
        exe=sm.cc(z,'guest',prefix+'\n'+source)
        vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
        jobs=[(B*(61+4*e if e<16 else 320+13*(e-16) if e<40 else 61+4*(e-40) if e<56 else 900+13*(e-56)),4*B)for e in range(64)]
        truth=bytearray(v)
        for e,(p,n) in enumerate(jobs):truth[p:p+n]=oracle.payload(e+1,n,True)
        rows=[]
        for density in args.density:
            d=z/density;d.mkdir();f=gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            img=f['image'];seed=img.read_bytes();bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
            base_log=nt.cli('ntfscat',str(img),'/$LogFile')
            assert base_log and set(base_log)=={255},'seed must have exact initial empty native log'
            before=sm.native_records(seed,f['ids'])
            assert len(seed)==128<<20
            assert exact_image(seed,before[0][0],v)==seed
            expected=exact_image(seed,before[0][0],truth)
            for trial in range(args.trials):
                modes=['shadow'] if args.shadow else ['baseline','candidate','ntfs3']
                rot=(trial+(density=='dense'))%len(modes);order=modes[rot:]+modes[:rot]
                for mode in order:
                    w=d/f'{mode}-{trial}';w.mkdir();im=w/'disk.img'
                    # Same regular file preparation and flush for both arms.
                    with im.open('wb')as fp:
                        fp.write(seed);fp.flush();os.fsync(fp.fileno())
                    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
                    for flag in ('small','revisit','entropy'):entries.append((flag,0o100400,b'1',0,0))
                    if mode in ('candidate','shadow'):entries.append((mode,0o100400,b'1',0,0))
                    roadko=ko if mode=='baseline' else candidate
                    entries+=native_modules if mode=='ntfs3'else [('rust_ntfs.ko',0o100400,roadko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
                    rd=w/'writer.gz';rd.write_bytes(rg.typed.newc(entries))
                    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                        fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
                    io={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',re.search(r'MATCH_RESULT ([^\r\n]+)',log)[1])}
                    measured=[tuple(map(int,m))for m in re.findall(r'MATCH_PW (\d+) (\d+) (\d+) (\d+)',log)]
                    fs=[int(t)for _,t in re.findall(r'MATCH_FS (\d+) (\d+)',log)]
                    assert [x[0]for x in measured]==list(range(64))and len(fs)==64
                    raw=im.read_bytes();now=sm.native_records(raw,f['ids'])
                    assert tuple(now[0][1][1:3])==tuple(measured[-1][2:4])and now[1][1]==before[1][1]
                    counters=None
                    if mode!='ntfs3':
                        matches=re.findall(r'STANDARD_SUMMARY ([^\r\n]+)',log);assert len(matches)==1
                        counters={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',matches[0])}
                        assert counters['rc']==counters['errors']==0 and counters['batches']==64 and counters['pages']==256
                        assert now==before and all(tuple(x[2:4])==before[0][1][1:3] for x in measured)
                        if raw!=expected:
                            off=next(i for i,(a,b) in enumerate(zip(raw,expected)) if a!=b)
                            raise ValueError(f'full-image oracle mismatch: {mode} at {off}')
                        assert nt.cli('ntfscat',str(im),'/$LogFile')==base_log
                    else:
                        ctl=f['ranges'][2];assert raw[ctl:ctl+38*B]==seed[ctl:ctl+38*B]
                    for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap)]: assert nt.cli('ntfscat',str(im),'/'+name)==val
                    native_rd=rg.typed.native_init(w,k,native,[bytes(truth),r]);rg.base.runvm(k,im,native_rd,readonly=True)
                    assert im.read_bytes()==raw
                    if mode!='ntfs3':
                        verify=w/'verify.gz';verify.write_bytes(rg.typed.newc(entries+[('verify',0o100400,b'1',0,0)]))
                        assert 'STANDARD_REOPEN=PASS' in rg.base.runvm(k,im,verify)
                        assert im.read_bytes()==raw
                    row=dict(case=density,trial=trial+1,mode=mode,order=order,source_bytes=64*4*B,
                             exact_image=mode!='ntfs3',native_readonly=True,standard_reopen=mode!='ntfs3',
                             seed_sha256=sm.sha(seed),module_sha256=sm.sha(native_modules[-1][2] if mode=='ntfs3'else roadko),
                             guest_sha256=sm.sha(exe),pwrite_ns=[j[1]for j in measured],fsync_ns=fs,
                             counters=counters,**io)
                    row['cpu'],row['block_ms']=collect(log)
                    m=re.findall(r'STANDARD_VALIDATION ([^\r\n]+)',log)
                    if mode in ('candidate','shadow'):
                        assert len(m)==1
                        vd={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',m[0])}
                        assert vd['grouped']==vd['log_batch']==1 and vd['shadow']==(mode=='shadow')
                        assert vd['log_pages']==len(base_log)//B and vd['log_batches']==len(base_log)//(32*B)==16
                        assert vd['calls']==vd['hits']==64 and vd['full']==0
                        mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512)
                        records=nt.get(mr,nt.data(mr)[0]+48,'Q')//1024
                        assert vd['bytes']==(records*1024+4096+(records+7)//8+(len(seed)//B+7)//8)*64 and vd['spans'] and vd['batches']
                        assert vd['pages']==vd['native_blocks']==vd['hot']+vd['fallback']
                        row['validation']=vd
                    else:assert not m
                    rows.append(row);print('VALIDATION_ROW '+json.dumps(row),flush=True);im.unlink()
        return rows
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--baseline',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True);p.add_argument('--shadow',action='store_true')
    p.add_argument('--density',choices=['dense','sparse'],nargs='+',default=['sparse','dense']);p.add_argument('--trials',type=int,default=3)
    print('VALIDATION_CLEAN_PASS rows='+str(len(run(p.parse_args()))))
