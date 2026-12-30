#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary fixed allocated DATA comparison of exact baseline/shadow and conditional NORMAL fast.
Fresh synthetic regular-file NTFS clones only. Stock changes native metadata and is contextual."""
import argparse,fcntl,json,os,re,subprocess as sp,sys,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'standard-data-only'))
import compare_session_shadow as s
sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B
from guest_cpu import attach,collect
def fields(log,tag):
    found=re.findall(r'^'+tag+r' ([^\r\n]+)',log,re.M)
    assert len(found)==1,(tag,found)
    return {k:int(v)for k,v in re.findall(r'(\w+)=(-?\d+)',found[0])}
def zero(mode,calls=0):
    base=dict(strict_terminal=0,maps=int(bool(calls)),map_pages=4096 if calls else 0,
              prospective=max(0,calls-1),acknowledgements=calls,mismatches=0,oracle_rejects=0,pending=0)
    if mode=='shadow':return dict(base,normal_shadow=1,live_exact=1,full_compares=calls)
    assert mode=='fast'
    return dict(base,normal_fast=1,assumes_no_raw_metadata_writers=1,live_home_control=1,member_compares=calls,
                full_census=int(bool(calls)),omitted_census=max(0,calls-1),observed_error=0)
def main(a):
    assert os.geteuid()!=0 and a.trials>0
    modules=dict(baseline=a.baseline,shadow=a.shadow,fast=a.fast)
    for p in modules.values():assert p.is_file()and not p.is_symlink()
    binaries={n:p.read_bytes()for n,p in modules.items()};k=Path(os.environ['RK_SWAP_MODULES'])
    native_modules=[(Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
    with tempfile.TemporaryDirectory(prefix='rntfs-fast-clean-')as tmp:
        z=Path(tmp);native=sm.stock_init(z)
        source=(H.parent/'registered-sf'/'stock_cap_guest.c').read_text()
        def sub(x,y):
            nonlocal source
            assert source.count(x)==1,(x,source.count(x));source=source.replace(x,y)
        beg=source.index(' else module("/rust_ntfs.ko",');end=source.index(' int entropy=',beg)
        opts='standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1'
        source=source[:beg]+f' else module("/rust_ntfs.ko",access("/fast",F_OK)==0?"{opts} standard_normal_contract_fast=1":access("/shadow",F_OK)==0?"{opts} standard_normal_contract_shadow=1":"{opts}");\n'+source[end:]
        sub('stock?"iocharset=utf8":"experimental_overwrite"','stock?"iocharset=utf8":access("/fast",F_OK)==0?"standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers":access("/shadow",F_OK)==0?"standard_data_only,standard_normal_contract_shadow_no_raw_writers":"standard_data_only"')
        sub('stock?"ntfs3":"rustntfs"','stock?"ntfs3":"rntfsstdlab"')
        sub('step=small?1:per?8:128;','step=small?(access("/group4",F_OK)==0?4:1):per?8:128;')
        sub('int f=open("/mnt/stream.bin",O_RDWR);','''if(access("/verify",F_OK)==0){
          ck(!umount("/mnt"),"clean verify close");int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"reopen log");msgs[nr]=0;
          const char *tags[]={"STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};
          for(unsigned i=0;i<2;i++){char *line=strstr(msgs,tags[i]);if(line){char *end=strchr(line,'\\n');ck(end!=NULL,"reopen summary");printf("REOPEN_SESSION %.*s\\n",(int)(end-line),line);}}
          puts("STANDARD_REOPEN=PASS");stop(1);return 0;}
          int f=open("/mnt/stream.bin",O_RDWR);''')
        sub('char *str=msgs;','''char *str=msgs;
          const char *tags[]={"STANDARD_SUMMARY ","STANDARD_CENSUS_PLAN ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_SESSION_SUMMARY ","STANDARD_FAST_SUMMARY "};
          for(unsigned i=0;i<6;i++){char *line=strstr(msgs,tags[i]);if(line){char *e=strchr(line,'\\n');ck(e!=NULL,"summary");printf("%.*s\\n",(int)(e-line),line);}}
          str=msgs;''')
        prefix,source=attach((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0],source)
        exe=sm.cc(z,'guest',prefix+'\n'+source)
        vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
        jobs=[(B*(61+4*e if e<16 else 320+13*(e-16) if e<40 else 61+4*(e-40) if e<56 else 900+13*(e-56)),4*B)for e in range(64)]
        truth=bytearray(v)
        for e,(off,n) in enumerate(jobs):truth[off:off+n]=oracle.payload(e+1,n,True)
        rows=[]
        for density in a.density:
            d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            img=f['image'];seed=img.read_bytes();assert len(seed)==128<<20
            bitmap=nt.cli('ntfscat',str(img),'/$Bitmap');base_log=nt.cli('ntfscat',str(img),'/$LogFile')
            assert base_log and set(base_log)=={255};before=sm.native_records(seed,f['ids'])
            assert s.exact_image(seed,before[0][0],v)==seed
            expected=s.exact_image(seed,before[0][0],truth)
            for trial in range(a.trials):
                order=[*binaries,'ntfs3'];rotation=(trial+(density=='dense'))%len(order);order=order[rotation:]+order[:rotation]
                for mode in order:
                    w=d/f'{mode}-{trial}';w.mkdir();im=w/'disk.img'
                    with im.open('wb')as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
                    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
                    for flag in ('small','revisit','entropy'):entries.append((flag,0o100400,b'1',0,0))
                    if a.fsync_group==4:entries.append(('group4',0o100400,b'1',0,0))
                    if mode in ('fast','shadow'):entries.append((mode,0o100400,b'1',0,0))
                    entries+=native_modules if mode=='ntfs3'else [('rust_ntfs.ko',0o100400,binaries[mode],0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
                    rd=w/'writer.gz';rd.write_bytes(rg.typed.newc(entries))
                    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                        fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
                    assert 'WARNING:' not in log and 'BUG:' not in log
                    io=fields(log,'MATCH_RESULT')
                    measured=[tuple(map(int,m))for m in re.findall(r'MATCH_PW (\d+) (\d+) (\d+) (\d+)',log)]
                    fs=[int(t)for _,t in re.findall(r'MATCH_FS (\d+) (\d+)',log)]
                    groups=64//a.fsync_group;assert [x[0]for x in measured]==list(range(64))and len(fs)==groups
                    raw=im.read_bytes();now=sm.native_records(raw,f['ids'])
                    assert tuple(now[0][1][1:3])==tuple(measured[-1][2:4])and now[1][1]==before[1][1]
                    row=dict(case=density,trial=trial+1,mode=mode,order=order,source_bytes=64*4*B,fsync_group=a.fsync_group,
                             acknowledged_groups=groups,exact_image=mode!='ntfs3',native_readonly=True,standard_reopen=mode!='ntfs3',
                             seed_sha256=sm.sha(seed),module_sha256=sm.sha(native_modules[-1][2] if mode=='ntfs3'else binaries[mode]),guest_sha256=sm.sha(exe),
                             pwrite_ns=[j[1]for j in measured],fsync_ns=fs,**io)
                    if mode!='ntfs3':
                        counters=fields(log,'STANDARD_SUMMARY');assert counters['rc']==counters['errors']==0 and counters['pages']==256
                        calls=counters['batches'];assert groups<=calls<=64
                        if a.fsync_group==1:assert calls==64
                        assert io['warm_flush']==io['cold_flush']==calls,'actual device checked flushes'
                        assert now==before and all(tuple(x[2:4])==before[0][1][1:3] for x in measured)
                        if raw!=expected:
                            off=next(i for i,(x,y) in enumerate(zip(raw,expected)) if x!=y);raise ValueError(f'full-image oracle mismatch: {mode} at {off}')
                        assert nt.cli('ntfscat',str(im),'/$LogFile')==base_log
                        row['counters']=counters
                        cp=fields(log,'STANDARD_CENSUS_PLAN')
                        assert set(cp)=={'records','groups','spans','bytes'}
                        assert cp['groups']==(cp['records']+3)//4 and 0<cp['spans']<=cp['groups']<=1024 and cp['bytes']==4096+16+1024*24
                        vd=fields(log,'STANDARD_VALIDATION')
                        assert vd['grouped']==vd['shadow']==0 and vd['log_batch']==1 and vd['log_ns']>0 and vd['census_ns']>0
                        assert vd['log_pages']==len(base_log)//B and vd['log_batches']==len(base_log)//(32*B)==16
                        scans=1 if mode=='fast' else calls
                        assert vd['calls']==vd['hits']==scans and vd['full']==0
                        mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512)
                        records=nt.get(mr,nt.data(mr)[0]+48,'Q')//1024
                        assert records==cp['records']
                        assert vd['bytes']==(records*1024+4096+(records+7)//8+(len(seed)//B+7)//8)*scans
                        assert vd['context_bytes']==4096*scans
                        nb,_=s.native_mft_extent_counts(seed,f['ids']);assert vd['native_blocks']==nb*scans
                        assert vd['spans']==vd['pages']==vd['hot']==vd['fallback']==vd['batches']==0
                        cd=fields(log,'STANDARD_CONTROL');assert cd['grouped']==1 and cd['shadow']==cd['negative']==0
                        assert cd['ns']>0 and cd['calls']==cd['spans']==calls and cd['bytes']==cd['calls']*38*B
                        assert cd['pages']==cd['calls']*38==cd['hot']+cd['fallback'] and cd['batches']>0
                        row.update(census_plan=cp,validation=vd,control=cd)
                        if mode in ('shadow','fast'):
                            tag='STANDARD_SESSION_SUMMARY'if mode=='shadow'else 'STANDARD_FAST_SUMMARY'
                            sv=fields(log,tag);assert sv==zero(mode,calls),sv;row['session']=sv
                        else:assert 'STANDARD_FAST_SUMMARY' not in log and 'STANDARD_SESSION_SUMMARY' not in log
                    else:
                        ctl=f['ranges'][2];assert raw[ctl:ctl+38*B]==seed[ctl:ctl+38*B]
                    for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap)]: assert nt.cli('ntfscat',str(im),'/'+name)==val
                    native_rd=rg.typed.native_init(w,k,native,[bytes(truth),r]);ro_log=rg.base.runvm(k,im,native_rd,readonly=True)
                    assert 'WARNING:' not in ro_log and 'BUG:' not in ro_log and im.read_bytes()==raw
                    if mode!='ntfs3':
                        verify=w/'verify.gz';verify.write_bytes(rg.typed.newc(entries+[('verify',0o100400,b'1',0,0)]))
                        reopen_log=rg.base.runvm(k,im,verify);assert 'STANDARD_REOPEN=PASS' in reopen_log and 'WARNING:' not in reopen_log and 'BUG:' not in reopen_log
                        if mode in ('fast','shadow'):
                            tag='STANDARD_SESSION_SUMMARY'if mode=='shadow'else 'STANDARD_FAST_SUMMARY'
                            rv=fields(reopen_log,'REOPEN_SESSION '+tag);assert rv==zero(mode),rv;row['reopen_session']=rv
                        else:assert 'REOPEN_SESSION ' not in reopen_log
                        assert im.read_bytes()==raw
                    row['cpu'],row['block_ms']=collect(log)
                    rows.append(row);print('STANDARD_FAST_ROW '+json.dumps(row),flush=True);im.unlink()
        return rows
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for v in ('baseline','shadow','fast'):p.add_argument('--'+v,type=Path,required=True)
    p.add_argument('--density',choices=['dense','sparse'],nargs='+',default=['sparse','dense'])
    p.add_argument('--trials',type=int,default=4);p.add_argument('--fsync-group',type=int,choices=[1,4],default=1)
    a=p.parse_args();print('STANDARD_FAST_MATRIX_PASS rows='+str(len(main(a))),flush=True)
