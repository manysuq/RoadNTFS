#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Clean, matched single-guest #63 / Witness model / split-control / ntfs3.
No existing image argument, device argument, interrupted writes or fault modes.
"""
import argparse,fcntl,hashlib,json,os,re,struct,subprocess as sp,sys,tempfile
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'registered-sf'))
import stock_matrix as sm
gate,oracle,rg,nt,B=sm.gate,sm.oracle,sm.rg,sm.nt,4096
def certificate(wire,first,old,new):
    # Independent integer-bit extraction; whole-image model computes its
    # own old destination bytes before overwriting, not via a guest trace.
    votes=[]
    for a,b in zip(old,new,strict=True):
        assert len(a)==len(b)==B
        x,y=int.from_bytes(a,'little'),int.from_bytes(b,'little')
        d=x^y
        if d:
            bit=(d&-d).bit_length()-1
            votes.append((bit<<1)|((y>>bit)&1))
            assert ((x>>bit)&1)!=votes[-1]%2
        else:votes.append(65536)
    assert len(votes)==4
    z=bytearray(wire);z[:8]=b'WSCLEAN1'
    struct.pack_into('<5I',z,1680,first,*votes)
    struct.pack_into('<I',z,B-4,rg.typed.crc(z[:-4]))
    return bytes(z)
def run(args):
    assert os.geteuid()!=0 and args.trials>0
    mods={}
    for name,p in ([] if args.census else [('strict',args.strict),('witness',args.witness)]):
        assert p is not None and p.is_file()and not p.is_symlink();mods[name]=p.read_bytes()
    if args.fast_module:
        assert args.fast_module.is_file()and not args.fast_module.is_symlink()
        mods['fast']=args.fast_module.read_bytes()
    assert len(set(mods.values()))==len(mods)
    assert not (args.shadow or args.transport or args.census) or args.fast_module
    assert not args.census or args.transport
    assert not args.final_profile or (args.census and not args.shadow)
    k=Path(os.environ['RK_SWAP_MODULES'])
    native_modules=[(Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
    with tempfile.TemporaryDirectory(prefix='rntfs-witness-clean-')as tmp:
        z=Path(tmp);native=sm.stock_init(z)
        source=(here.parent/'registered-sf'/'stock_cap_guest.c').read_text()
        anchor='access("/adaptive",F_OK)==0?'
        assert source.count(anchor)==1
        opts=source.split(anchor)[1].split('":',1)[0].strip()[1:]
        source=source.replace(anchor,'access("/witness",F_OK)==0?"'+opts+' witness_clean=1":\naccess("/split",F_OK)==0?"'+opts+' witness_clean=1 witness_split=1":\n'+anchor)
        if args.fast_module:
            anchor='access("/adaptive",F_OK)==0?'
            source=source.replace(anchor,'access("/fast",F_OK)==0?"'+opts+' witness_clean=1 ws_fast=1":\naccess("/shadow",F_OK)==0?"'+opts+' witness_clean=1 ws_fast=1 ws_shadow=1":\n'+anchor)
        if args.transport:
            anchor='access("/adaptive",F_OK)==0?'
            source=source.replace(anchor,'access("/wave",F_OK)==0?"'+opts+' witness_clean=1 ws_fast=1 ws_wave=1":\naccess("/wave_shadow",F_OK)==0?"'+opts+' witness_clean=1 ws_fast=1 ws_wave=1 ws_shadow=1":\n'+anchor)
        if args.census:
            anchor='access("/adaptive",F_OK)==0?'
            source=source.replace(anchor,'access("/census",F_OK)==0?"'+opts+' witness_clean=1 ws_fast=1 ws_wave=1 ws_census=1":\naccess("/census_profile",F_OK)==0?"'+opts+' witness_clean=1 ws_fast=1 ws_wave=1 ws_census=1 ws_final_profile=1":\naccess("/census_shadow",F_OK)==0?"'+opts+' witness_clean=1 ws_fast=1 ws_wave=1 ws_census=1 ws_census_shadow=1 ws_shadow=1":\n'+anchor)
        anchor='str=msgs;\n  while((str=strstr(str,"S_INTERVAL epoch="))'
        assert source.count(anchor)==1
        source=source.replace(anchor,'str=msgs;\n  if((str=strstr(str,"WITNESS_VIRTUAL ordinary-only"))!=NULL){char *e=strchr(str,\'\\n\');ck(e!=NULL,"capability");printf("CAP %.*s\\n",(int)(e-str),str);}\n  '+anchor)
        if args.fast_module:
            anchor='str=msgs;\n  while((str=strstr(str,"S_INTERVAL epoch="))'
            source=source.replace(anchor,'str=msgs;\n  if((str=strstr(str,"WS_FAST_COUNTS "))!=NULL){char *e=strchr(str,\'\\n\');ck(e!=NULL,"fast counters");printf("%.*s\\n",(int)(e-str),str);}\n  '+anchor)
        if args.transport:
            anchor='str=msgs;\n  while((str=strstr(str,"S_INTERVAL epoch="))'
            source=source.replace(anchor,'str=msgs;\n  if((str=strstr(str,"WS_WAVE_COUNTS "))!=NULL){char *e=strchr(str,\'\\n\');ck(e!=NULL,"wave counters");printf("%.*s\\n",(int)(e-str),str);}\n  '+anchor)
        if args.census:
            anchor='str=msgs;\n  while((str=strstr(str,"S_INTERVAL epoch="))'
            source=source.replace(anchor,'str=msgs;\n  if((str=strstr(str,"WS_CENSUS_COUNTS "))!=NULL){char *e=strchr(str,\'\\n\');ck(e!=NULL,"census counters");printf("%.*s\\n",(int)(e-str),str);}\n  '+anchor)
        if args.final_profile:
            source=source.replace(anchor,'str=msgs;\n  if((str=strstr(str,"WS_FINAL_PROFILE "))!=NULL){char *e=strchr(str,\'\\n\');ck(e!=NULL,"final profile counters");printf("%.*s\\n",(int)(e-str),str);}\n  '+anchor)
        anchor='int f=open("/mnt/stream.bin",O_RDWR);'
        assert source.count(anchor)==1
        source=source.replace(anchor,'if(access("/verify",F_OK)==0){ck(!umount("/mnt"),"clean verify close");puts("WITNESS_CLEAN_REOPEN=PASS");stop(1);return 0;}\n '+anchor)
        if args.fast_module:
            sys.path.insert(0,str(here.parent/'witness-profile'))
            from guest_cpu import attach
            prefix,source=attach((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0],source)
        else:prefix=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]
        exe=sm.cc(z,'guest',prefix+'\n'+source)
        vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
        jobs=[[(B*(61+4*e if e<16 else 320+13*(e-16) if e<40 else 61+4*(e-40) if e<56 else 900+13*(e-56)),4*B)]for e in range(64)]
        truth=bytearray(v)
        for e,[(p,n)] in enumerate(jobs):truth[p:p+n]=oracle.payload(e+1,n,True)
        rows=[]
        for density in args.density:
            d=z/density;d.mkdir();f=gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            img=f['image'];seed=img.read_bytes();bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
            before=sm.native_records(seed,f['ids'])
            assert len(seed)==128<<20
            for trial in range(args.trials):
                modes=(['census','census_profile','ntfs3'] if args.final_profile else ['census_shadow'] if args.shadow else ['wave','census','ntfs3']) if args.census else (['wave_shadow'] if args.shadow else ['witness','fast','wave','ntfs3']) if args.transport else ['shadow'] if args.shadow else ['strict','witness','fast','ntfs3'] if args.fast_module else ['strict','witness','split','ntfs3']
                n=(trial+(density=='dense'))%(len(modes) if args.final_profile else 4);order=modes[n:]+modes[:n]
                for mode in order:
                    w=d/f'{mode}-{trial}';w.mkdir();im=w/'disk.img';im.write_bytes(seed)
                    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
                    for flag in ('small','revisit','entropy', 'adaptive' if mode=='strict' else mode):entries.append((flag,0o100400,b'1',0,0))
                    entries+=native_modules if mode=='ntfs3'else [('rust_ntfs.ko',0o100400,mods['fast' if mode in ('fast','shadow','wave','wave_shadow','census','census_profile','census_shadow') else 'strict'if mode=='strict'else'witness'],0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
                    rd=w/'writer.gz';rd.write_bytes(rg.typed.newc(entries))
                    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                        fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
                    io={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',re.search(r'MATCH_RESULT ([^\r\n]+)',log)[1])}
                    measured=[tuple(map(int,m))for m in re.findall(r'MATCH_PW (\d+) (\d+) (\d+) (\d+)',log)]
                    fs=[int(t)for _,t in re.findall(r'MATCH_FS (\d+) (\d+)',log)]
                    assert [x[0]for x in measured]==list(range(64))and len(fs)==64
                    raw=im.read_bytes();now=sm.native_records(raw,f['ids'])
                    assert tuple(now[0][1][1:3])==tuple(measured[-1][2:4])and now[1][1]==before[1][1]
                    cap=None
                    if mode=='ntfs3':
                        ctl=f['ranges'][2];assert raw[ctl:ctl+38*B]==seed[ctl:ctl+38*B];want_res=r
                    else:
                        witness=mode in ('witness','split','fast','shadow','wave','wave_shadow','census','census_profile','census_shadow');cap=re.findall(r'CAP WITNESS_VIRTUAL ordinary-only atomic_min=(\d+) atomic_max=(\d+) split=(\d+)',log)
                        if witness:assert len(cap)==1 and int(cap[0][2])==(mode=='split')
                        else:assert not cap
                        expected,visible,routes,_,_,_=oracle.model(dict(f,image=im),seed,[len(v),len(r)],jobs,{e+1:m for e,_,m,c in measured},1,4,True,one_mount=True,fixed_pipeline=True,fixed_late=True,entropy=True,s_layout=2,witness_certificate=certificate if witness else None)
                        out=re.findall(r'MATCH_ROUTE JOINT_ROUTE epoch=(\d+) ([SF]) first=(\d+) pages=(\d+)',log)
                        assert [(int(e),s,int(o),int(n))for e,s,o,n in out]==[x[:4]for x in routes]and all(x[1]=='S'for x in routes)
                        assert visible[0]==truth
                        if raw!=expected:
                            off=next(i for i,(a,b) in enumerate(zip(raw,expected)) if a!=b)
                            raise ValueError(f'full-image oracle mismatch: {mode} at {off}')
                        want_res=visible[1]
                    for name,val in [('stream.bin',truth),('lab-reserved.bin',want_res),('$Bitmap',bitmap)]: assert nt.cli('ntfscat',str(im),'/'+name)==val
                    native_rd=rg.typed.native_init(w,k,native,[bytes(truth),want_res]);rg.base.runvm(k,im,native_rd,readonly=True)
                    assert im.read_bytes()==raw
                    if mode in ('witness','split','fast','shadow','wave','wave_shadow','census','census_profile','census_shadow'):
                        # Reopen with Road itself as well. This runs the latest
                        # vote-checker after all three banks have wrapped many
                        # times. Permit no changed byte from this extra mount.
                        verify=w/'verify.gz'
                        verify.write_bytes(rg.typed.newc(entries+[('verify',0o100400,b'1',0,0)]))
                        assert 'WITNESS_CLEAN_REOPEN=PASS' in rg.base.runvm(k,im,verify)
                        assert im.read_bytes()==raw
                    row=dict(case=density,trial=trial+1,mode=mode,order=order,source_bytes=64*4*B,
                             exact_image=mode!='ntfs3',native_readonly=True,atomic=cap,
                             seed_sha256=sm.sha(seed),module_sha256=sm.sha(native_modules[-1][2] if mode=='ntfs3'else mods['fast' if mode in ('fast','shadow','wave','wave_shadow','census','census_profile','census_shadow') else 'strict'if mode=='strict'else'witness']),
                             pwrite_ns=[j[1]for j in measured],fsync_ns=fs,**io)
                    if args.fast_module:
                        from guest_cpu import collect
                        row['cpu'],row['block_ms']=collect(log)
                        hits=re.findall(r'WS_FAST_COUNTS prior=(\d+) cursor=(\d+) scratch=(\d+) shadow=(\d+)',log)
                        if mode in ('fast','shadow','wave','wave_shadow','census','census_profile','census_shadow'):
                            assert len(hits)==1
                            a,b,c,shadow_hit=map(int,hits[0]);assert a==b==62 and c>=60 and shadow_hit==(mode in ('shadow','wave_shadow','census_shadow'))
                            row['reuse']=[a,b,c,shadow_hit]
                        else:assert not hits
                    if args.transport:
                        wt=re.findall(r'WS_WAVE_COUNTS ([^\r\n]+)',log)
                        if mode in ('fast','wave','wave_shadow','census','census_profile','census_shadow'):
                            assert len(wt)==1
                            wd={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',wt[0])}
                            grouped=mode in ('wave','wave_shadow','census','census_profile','census_shadow')
                            assert wd['mode']==grouped and wd['reads']==256 and wd['decisions']==64
                            assert wd['groups']==(64 if grouped else 256) and wd['fences']==io['warm_flush']
                            row['wave']=wd
                        else:assert not wt
                    if args.census:
                        ct=re.findall(r'WS_CENSUS_COUNTS ([^\r\n]+)',log)
                        if mode in ('wave','census','census_profile','census_shadow'):
                            assert len(ct)==1
                            cd={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',ct[0])}
                            grouped=mode in ('census','census_profile','census_shadow')
                            assert cd['mode']==grouped and cd['shadow']==(mode=='census_shadow')
                            assert cd['calls']==cd['hits']==64 and cd['full']==0 and cd['bytes']>0
                            assert cd['hot']+cd['fallback']==cd['pages']
                            if grouped:assert cd['spans'] and cd['pages']==cd['native_blocks'] and cd['batches']
                            else:assert not(cd['spans'] or cd['pages'] or cd['batches'])
                            row['census']=cd
                        else:assert not ct
                    if args.final_profile:
                        fp=re.findall(r'WS_FINAL_PROFILE ([^\r\n]+)',log)
                        if mode=='census_profile':
                            assert len(fp)==1
                            row['profile']={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',fp[0])}
                            assert row['profile']['publish_calls']==64 and row['profile']['data_calls']==64
                        else:assert not fp
                    rows.append(row);print('WITNESS_ROW '+json.dumps(row),flush=True)
                    im.unlink()
        return rows
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--strict',type=Path);p.add_argument('--witness',type=Path)
    p.add_argument('--density',choices=['dense','sparse'],nargs='+',default=['sparse','dense']);p.add_argument('--trials',type=int,default=3)
    p.add_argument('--fast-module',type=Path);p.add_argument('--shadow',action='store_true');p.add_argument('--transport',action='store_true');p.add_argument('--census',action='store_true');p.add_argument('--final-profile',action='store_true')
    r=run(p.parse_args());print('WITNESS_CLEAN_PASS rows='+str(len(r)))
