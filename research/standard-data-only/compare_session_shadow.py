#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Clean synthetic Standard DATA-only vs stock NTFS3. No device input or cut mode."""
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

def native_mft_extent_counts(seed,ids):
    # Independent host native mapping pairs from the ORIGINAL FILE 0.
    # Canonical protected source groups are the target/reserve FILE groups
    # and the $Volume primary guard. Every other logical group is read
    # in the current scalar native census with its exact partial length.
    mft_at=nt.get(seed,48,'Q')*B
    mr=nt.rec_decode(seed[mft_at:mft_at+1024],512)
    at,_,_,runs=nt.data(mr)
    records=nt.get(mr,at+48,'Q')//1024
    protected={nt.mapstart(runs,(n//4)*B,B,B)for n in (3,*ids[:2])}
    assert len(protected)==3
    lengths=[];seen=set()
    for n in range(0,records,4):
        disk=nt.mapstart(runs,n*1024,B,B)
        assert disk not in seen;seen.add(disk)
        if disk not in protected:lengths.append(min(records-n,4)*1024)
    assert protected<=seen and lengths
    return len(lengths),sum(lengths)

def run(args):
    assert os.geteuid()!=0 and args.module.is_file()and not args.module.is_symlink() and args.trials>0
    assert not args.census_plan or args.candidate_module is not None
    assert not args.validation_mode or (args.census_plan and args.candidate_module is not None)
    assert not args.control_mode or (args.validation_mode in ('scalar','transport') and args.census_plan and args.candidate_module is not None)
    assert args.validation_mode!='scalar' or args.control_mode is not None
    assert not args.joint_best or (args.candidate_module is not None and args.census_plan and not args.control_mode and not args.validation_mode and not args.phase_profile)
    isolated=args.bitmap_mode or args.mft_equality_mode or args.session_shadow
    assert not (args.bitmap_mode and args.mft_equality_mode)
    assert not isolated or (args.joint_best and args.census_plan and args.candidate_module is not None)
    ko=args.module.read_bytes();k=Path(os.environ['RK_SWAP_MODULES'])
    binaries={'standard':ko}
    if args.candidate_module is not None:
        assert args.candidate_module.is_file()and not args.candidate_module.is_symlink()
        binaries['candidate']=args.candidate_module.read_bytes()
        if isolated and not args.session_shadow:assert binaries['candidate']==ko,'compare the same compiled source; only exact proof flags differ'
    native_modules=[(Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
    with tempfile.TemporaryDirectory(prefix='rntfs-standard-clean-')as tmp:
        z=Path(tmp);native=sm.stock_init(z)
        source=(HERE.parent/'registered-sf'/'stock_cap_guest.c').read_text()
        def sub(a,b):
            nonlocal source
            assert source.count(a)==1,(a,source.count(a));source=source.replace(a,b)
        start=source.index(' else module("/rust_ntfs.ko",');end=source.index(' int entropy=',start)
        base_opts='standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048'
        if args.session_shadow:
            both=base_opts+' standard_log_batch=1 standard_control_grouped=1'
            extra=' standard_normal_contract_shadow=1'
            source=source[:start]+f' else module("/rust_ntfs.ko",access("/validation_candidate",F_OK)==0?"{both}{extra}":"{both}");\n'+source[end:]
        elif args.bitmap_mode:
            both=base_opts+' standard_log_batch=1 standard_control_grouped=1'
            extra=' standard_bitmap_plan=1'+(' standard_bitmap_shadow=1'if args.bitmap_mode=='shadow'else '')
            source=source[:start]+f' else module("/rust_ntfs.ko",access("/validation_candidate",F_OK)==0?"{both}{extra}":"{both}");\n'+source[end:]
        elif args.mft_equality_mode:
            both=base_opts+' standard_log_batch=1 standard_control_grouped=1'
            extra=' standard_mft_equality=1'+(' standard_mft_equality_shadow=1'if args.mft_equality_mode=='shadow'else '')
            source=source[:start]+f' else module("/rust_ntfs.ko",access("/validation_candidate",F_OK)==0?"{both}{extra}":"{both}");\n'+source[end:]
        elif args.joint_best:
            source=source[:start]+f' else module("/rust_ntfs.ko",access("/validation_candidate",F_OK)==0?"{base_opts} standard_log_batch=1 standard_control_grouped=1":"{base_opts}");\n'+source[end:]
        elif args.validation_mode:
            extra={'scalar':'','transport':'standard_grouped=1','log':'standard_log_batch=1',
                   'both':'standard_grouped=1 standard_log_batch=1',
                   'shadow':'standard_grouped=1 standard_log_batch=1 standard_validation_shadow=1'}[args.validation_mode]
            baseline_opts=base_opts
            if args.control_mode:
                # Only controls differ between the two identical module
                # builds/options; keep selected MFT/log transport the same.
                baseline_opts=(base_opts+' '+extra).strip()
                extra=(extra+' standard_control_grouped=1'+(' standard_control_shadow=1'if args.control_mode=='shadow'else '')).strip()
            source=source[:start]+f' else module("/rust_ntfs.ko",access("/validation_candidate",F_OK)==0?"{base_opts} {extra}":"{baseline_opts}");\n'+source[end:]
        else:
            source=source[:start]+f' else module("/rust_ntfs.ko","{base_opts}");\n'+source[end:]
        sub('stock?"iocharset=utf8":"experimental_overwrite"','stock?"iocharset=utf8":(access("/validation_candidate",F_OK)==0?"standard_data_only,standard_normal_contract_shadow_no_raw_writers":"standard_data_only")' if args.session_shadow else 'stock?"iocharset=utf8":"standard_data_only"')
        sub('stock?"ntfs3":"rustntfs"','stock?"ntfs3":"rntfsstdlab"')
        # Only the app's acknowledgement boundary changes, identically in
        # both arms. No writer option, guard or module source is changed.
        sub('step=small?1:per?8:128;','step=small?(access("/group4",F_OK)==0?4:1):per?8:128;')
        sub('int f=open("/mnt/stream.bin",O_RDWR);','if(access("/verify",F_OK)==0){ck(!umount("/mnt"),"clean verify close");puts("STANDARD_REOPEN=PASS");stop(1);return 0;}\n int f=open("/mnt/stream.bin",O_RDWR);')
        if args.session_shadow:
            sub('puts("STANDARD_REOPEN=PASS");stop(1);return 0;', '''int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"reopen log");msgs[nr]=0;char *line=strstr(msgs,"STANDARD_SESSION_SUMMARY ");if(line){char *end=strchr(line,'\\n');ck(end!=NULL,"reopen shadow");printf("REOPEN_SESSION %.*s\\n",(int)(end-line),line);}puts("STANDARD_REOPEN=PASS");stop(1);return 0;''')
        anchor='char *str=msgs;'
        if args.session_shadow:
            sub(anchor,anchor+'''\n  if((str=strstr(str,"STANDARD_SESSION_SUMMARY "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"session shadow summary");printf("MATCH_SESSION %.*s\\n",(int)(e-str),str);}
  str=msgs;''')
        sub(anchor,anchor+'''\n  if((str=strstr(str,"STANDARD_SUMMARY "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"standard summary");printf("%.*s\\n",(int)(e-str),str);}
  str=msgs;''')
        if args.phase_profile:
            sub(anchor,anchor+'''\n  if((str=strstr(str,"STANDARD_PHASE_MOUNT "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"mount phase");printf("MATCH_PHASE %.*s\\n",(int)(e-str),str);}
  str=msgs;
  if((str=strstr(str,"STANDARD_PHASE_WRITE "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"write phase");printf("MATCH_PHASE %.*s\\n",(int)(e-str),str);}
  str=msgs;''')
        if args.census_plan:
            sub(anchor,anchor+'''\n  if((str=strstr(str,"STANDARD_CENSUS_PLAN "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"census plan");printf("MATCH_PLAN %.*s\\n",(int)(e-str),str);}
  str=msgs;''')
        if args.validation_mode or args.joint_best:
            sub(anchor,anchor+'''\n  if((str=strstr(str,"STANDARD_VALIDATION "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"validation summary");printf("MATCH_VALIDATION %.*s\\n",(int)(e-str),str);}
  str=msgs;''')
        if args.control_mode or args.joint_best:
            sub(anchor,anchor+'''\n  if((str=strstr(str,"STANDARD_CONTROL "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"control summary");printf("MATCH_CONTROL %.*s\\n",(int)(e-str),str);}
  str=msgs;''')
        if args.bitmap_mode:
            sub(anchor,anchor+'''\n  if((str=strstr(str,"STANDARD_BITMAP "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"bitmap plan summary");printf("MATCH_BITMAP %.*s\\n",(int)(e-str),str);}
  str=msgs;''')
        if args.mft_equality_mode:
            sub(anchor,anchor+'''\n  if((str=strstr(str,"STANDARD_MFT_EQUALITY "))!=NULL){char *e=strchr(str,'\\n');ck(e!=NULL,"MFT equality summary");printf("MATCH_EQUALITY %.*s\\n",(int)(e-str),str);}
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
                order=[*binaries,'ntfs3']
                if len(order)==2:
                    if (trial+(density=='dense'))%2:order.reverse()
                else:
                    rotate=(trial+(density=='dense'))%len(order)
                    order=order[rotate:]+order[:rotate]
                for mode in order:
                    w=d/f'{mode}-{trial}';w.mkdir();im=w/'disk.img'
                    # Same regular file preparation and flush for both arms.
                    with im.open('wb')as fp:
                        fp.write(seed);fp.flush();os.fsync(fp.fileno())
                    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
                    for flag in ('small','revisit','entropy'):entries.append((flag,0o100400,b'1',0,0))
                    if args.fsync_group==4:entries.append(('group4',0o100400,b'1',0,0))
                    if (args.validation_mode or args.joint_best) and mode=='candidate':entries.append(('validation_candidate',0o100400,b'1',0,0))
                    entries+=native_modules if mode=='ntfs3'else [('rust_ntfs.ko',0o100400,binaries[mode],0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
                    rd=w/'writer.gz';rd.write_bytes(rg.typed.newc(entries))
                    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                        fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
                    assert 'WARNING:' not in log and 'BUG:' not in log, 'writer guest kernel warning'
                    io={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',re.search(r'MATCH_RESULT ([^\r\n]+)',log)[1])}
                    measured=[tuple(map(int,m))for m in re.findall(r'MATCH_PW (\d+) (\d+) (\d+) (\d+)',log)]
                    fs=[int(t)for _,t in re.findall(r'MATCH_FS (\d+) (\d+)',log)]
                    groups=64//args.fsync_group
                    assert [x[0]for x in measured]==list(range(64))and len(fs)==groups
                    raw=im.read_bytes();now=sm.native_records(raw,f['ids'])
                    assert tuple(now[0][1][1:3])==tuple(measured[-1][2:4])and now[1][1]==before[1][1]
                    counters=None
                    if mode!='ntfs3':
                        matches=re.findall(r'STANDARD_SUMMARY ([^\r\n]+)',log);assert len(matches)==1
                        counters={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',matches[0])}
                        assert counters['rc']==counters['errors']==0 and counters['pages']==256
                        # Each nonoverlapping fsync group must have native
                        # DATA completions; internal split batches are real
                        # overhead and are reported, not optimized away.
                        assert groups<=counters['batches']<=64
                        if args.fsync_group==1:assert counters['batches']==64
                        assert now==before and all(tuple(x[2:4])==before[0][1][1:3] for x in measured)
                        if raw!=expected:
                            off=next(i for i,(a,b) in enumerate(zip(raw,expected)) if a!=b)
                            raise ValueError(f'full-image oracle mismatch: {mode} at {off}')
                        assert nt.cli('ntfscat',str(im),'/$LogFile')==base_log
                    else:
                        ctl=f['ranges'][2];assert raw[ctl:ctl+38*B]==seed[ctl:ctl+38*B]
                    for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap)]: assert nt.cli('ntfscat',str(im),'/'+name)==val
                    native_rd=rg.typed.native_init(w,k,native,[bytes(truth),r]);ro_log=rg.base.runvm(k,im,native_rd,readonly=True);assert 'WARNING:' not in ro_log and 'BUG:' not in ro_log
                    assert im.read_bytes()==raw
                    if mode!='ntfs3':
                        verify=w/'verify.gz';verify.write_bytes(rg.typed.newc(entries+[('verify',0o100400,b'1',0,0)]))
                        reopen_log=rg.base.runvm(k,im,verify);assert 'STANDARD_REOPEN=PASS' in reopen_log and 'WARNING:' not in reopen_log and 'BUG:' not in reopen_log
                        if args.session_shadow:
                            reopen=re.findall(r'REOPEN_SESSION STANDARD_SESSION_SUMMARY ([^\r\n]+)',reopen_log)
                            if mode=='candidate':
                                assert len(reopen)==1,reopen
                                rv={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',reopen[0])}
                                assert rv==dict(normal_shadow=1,live_exact=1,strict_terminal=0,maps=0,map_pages=0,prospective=0,full_compares=0,acknowledgements=0,mismatches=0,oracle_rejects=0,pending=0),rv
                            else:assert not reopen
                        assert im.read_bytes()==raw
                    row=dict(case=density,trial=trial+1,mode=mode,order=order,source_bytes=64*4*B,
                             fsync_group=args.fsync_group,acknowledged_groups=groups,
                             exact_image=mode!='ntfs3',native_readonly=True,standard_reopen=mode!='ntfs3',
                             seed_sha256=sm.sha(seed),module_sha256=sm.sha(native_modules[-1][2] if mode=='ntfs3'else binaries[mode]),
                             guest_sha256=sm.sha(exe),pwrite_ns=[j[1]for j in measured],fsync_ns=fs,
                             counters=counters,**io)
                    if args.census_plan and (mode=='candidate' or ((args.validation_mode or isolated) and mode=='standard')):
                        found=re.findall(r'MATCH_PLAN STANDARD_CENSUS_PLAN ([^\r\n]+)',log)
                        assert len(found)==1,found
                        plan={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',found[0])}
                        assert set(plan)=={'records','groups','spans','bytes'}
                        assert plan['groups']==(plan['records']+3)//4 and 0<plan['spans']<=plan['groups']<=1024
                        assert plan['bytes']==4096+16+1024*24+(64 if args.bitmap_mode else 0)
                        row['census_plan']=plan
                    if args.validation_mode or args.joint_best:
                        found=re.findall(r'MATCH_VALIDATION STANDARD_VALIDATION ([^\r\n]+)',log)
                        if mode=='candidate' or ((args.control_mode or isolated) and mode=='standard'):
                            assert len(found)==1,found
                            vd={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',found[0])}
                            grouped=args.validation_mode in ('transport','both','shadow')
                            logbatch=args.joint_best or args.validation_mode in ('log','both','shadow')
                            assert vd['grouped']==int(grouped) and vd['log_batch']==int(logbatch) and vd['shadow']==int(args.validation_mode=='shadow')
                            assert vd['log_ns']>0 and vd['census_ns']>0
                            if logbatch:assert vd['log_pages']==len(base_log)//B and vd['log_batches']==len(base_log)//(32*B)==16
                            else:assert vd['log_pages']==vd['log_batches']==0
                            assert vd['calls']==vd['hits']==counters['batches'] and vd['full']==0
                            mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512)
                            records=nt.get(mr,nt.data(mr)[0]+48,'Q')//1024
                            assert records==row['census_plan']['records']
                            assert vd['bytes']==(records*1024+4096+(records+7)//8+(len(seed)//B+7)//8)*vd['calls']
                            assert vd['context_bytes']==4096*vd['hits']
                            if grouped:
                                assert vd['spans'] and vd['batches'] and vd['pages']==vd['native_blocks']==vd['hot']+vd['fallback']
                                assert vd['spans']%vd['calls']==0 and vd['spans']//vd['calls']<=row['census_plan']['spans']
                            else:assert vd['spans']==vd['pages']==vd['hot']==vd['fallback']==vd['batches']==0
                            row['validation']=vd
                        else:assert not found
                    if args.control_mode or args.joint_best:
                        found=re.findall(r'MATCH_CONTROL STANDARD_CONTROL ([^\r\n]+)',log)
                        if mode=='candidate' or ((args.control_mode or isolated) and mode=='standard'):
                            assert len(found)==1,found
                            cd={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',found[0])}
                            grouped=bool(isolated) or mode=='candidate';shadow=grouped and args.control_mode=='shadow'
                            assert cd['grouped']==int(grouped) and cd['shadow']==int(shadow)
                            assert cd['ns']>0 and cd['calls']==counters['batches'] and cd['bytes']==cd['calls']*38*B
                            assert cd['negative']==(2 if shadow else 0)
                            if grouped:
                                assert cd['spans']==cd['calls'] and cd['pages']==cd['calls']*38==cd['hot']+cd['fallback'] and cd['batches']>0
                            else:assert cd['spans']==cd['pages']==cd['hot']==cd['fallback']==cd['batches']==0
                            row['control']=cd
                        else:assert not found
                    if args.phase_profile and mode!='ntfs3':
                        def phase(kind,keys):
                            match=re.findall(r'MATCH_PHASE STANDARD_PHASE_'+kind+r' ([^\r\n]+)',log)
                            assert len(match)==1,(kind,match)
                            v={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',match[0])}
                            assert set(v)==set(keys) and all(t>0 for t in v.values())
                            return v
                        m=phase('MOUNT',('home','derive','clean','log','control','census'))
                        w=phase('WRITE',('batches','home','control','census','map','submit','fence','total'))
                        assert w['batches']==counters['batches']
                        assert sum(m.values())<=io['mount_ns']
                        assert sum(w[k]for k in ('home','control','census','map','submit','fence'))<=w['total']<=io['warm_ns']
                        row['phase_mount_ns'],row['phase_write_ns']=m,w
                    if args.bitmap_mode:
                        found=re.findall(r'MATCH_BITMAP STANDARD_BITMAP ([^\r\n]+)',log)
                        if mode!='ntfs3':
                            assert len(found)==1,found
                            bd={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',found[0])}
                            assert set(bd)=={'compiled','shadow','calls','live_bytes','key_bytes','independent'}
                            enabled=mode=='candidate';shadow=enabled and args.bitmap_mode=='shadow'
                            assert bd['compiled']==int(enabled) and bd['shadow']==int(shadow)
                            calls=counters['batches'] if enabled else 0
                            assert bd['calls']==calls and bd['key_bytes']==4096*calls
                            assert bd['live_bytes']==((row['census_plan']['records']+7)//8+(len(seed)//B+7)//8)*calls
                            assert bd['independent']==(calls if shadow else 0)
                            row['bitmap_plan']=bd
                        else:assert not found
                    if args.mft_equality_mode:
                        found=re.findall(r'MATCH_EQUALITY STANDARD_MFT_EQUALITY ([^\r\n]+)',log)
                        if mode!='ntfs3':
                            assert len(found)==1,found
                            ed={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',found[0])}
                            assert set(ed)=={'enabled','shadow','blocks','bytes','fast','fallback','independent','negative'}
                            enabled=mode=='candidate';shadow=enabled and args.mft_equality_mode=='shadow'
                            assert ed['enabled']==int(enabled) and ed['shadow']==int(shadow)
                            nb,nbytes=native_mft_extent_counts(seed,f['ids'])
                            calls=counters['batches']
                            assert nb*calls==row['validation']['native_blocks']
                            assert ed['blocks']==(nb*calls if enabled else 0)
                            assert ed['bytes']==(nbytes*calls if enabled else 0)
                            assert ed['blocks']==ed['fast']+ed['fallback']
                            assert ed['independent']==(ed['blocks'] if shadow else 0)
                            assert ed['negative']==(2 if shadow and ed['fast'] else 0)
                            row['mft_equality']=ed
                        else:assert not found
                    if args.session_shadow:
                        found=re.findall(r'MATCH_SESSION STANDARD_SESSION_SUMMARY ([^\r\n]+)',log)
                        if mode=='candidate':
                            assert len(found)==1,found
                            sv={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',found[0])}
                            calls=counters['batches'];assert sv==dict(normal_shadow=1,live_exact=1,strict_terminal=0,maps=1,map_pages=4096,prospective=calls-1,full_compares=calls,acknowledgements=calls,mismatches=0,oracle_rejects=0,pending=0),sv
                            row['session_shadow']=sv
                        else:assert not found
                    row['cpu'],row['block_ms']=collect(log)
                    rows.append(row);print('STANDARD_ROW '+json.dumps(row),flush=True);im.unlink()
        return rows
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--density',choices=['dense','sparse'],nargs='+',default=['sparse','dense']);p.add_argument('--trials',type=int,default=3)
    p.add_argument('--fsync-group',type=int,choices=[1,4],default=1)
    p.add_argument('--candidate-module',type=Path,help='Optional independently built Standard-only module; triple rotation on identical clone seed')
    p.add_argument('--phase-profile',action='store_true',help='Require diagnostic phase reports from separately instrumented Standard module(s)')
    p.add_argument('--census-plan',action='store_true',help='Require immutable census plan report from the candidate module')
    p.add_argument('--validation-mode',choices=['scalar','transport','log','both','shadow'],help='Separately staged #74 coherent transport/log options')
    p.add_argument('--control-mode',choices=['grouped','shadow'],help='Isolate optional exact control transport vs scalar on both identically staged modules')
    p.add_argument('--joint-best',action='store_true',help='Original Standard vs grouped+immutable plan+log/control exact transports (MFT scalar)')
    p.add_argument('--bitmap-mode',choices=['compiled','shadow'],help='Same joint-best module and options for both Road arms; vary only immutable bitmap/key hit proof')
    p.add_argument('--mft-equality-mode',choices=['compiled','shadow'],help='Same joint-best module (no bitmap plan), vary only exact scalar MFT equality primitive')
    p.add_argument('--session-shadow',action='store_true',required=True,help='Exact joint-best both arms; only candidate module + explicit dual opt-in differs')
    a=p.parse_args();assert a.session_shadow and a.joint_best and a.census_plan and a.candidate_module and not a.bitmap_mode and not a.mft_equality_mode
    print('STANDARD_CLEAN_PASS rows='+str(len(run(a))))
