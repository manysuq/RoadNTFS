#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary matched synthetic native Direct Standard vs stock; never real devices."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,struct,subprocess,sys,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
P=HERE.parent/'standard-direct-compare'/'test.py'
spec=importlib.util.spec_from_file_location('compare_ref',P);cmp=importlib.util.module_from_spec(spec);spec.loader.exec_module(cmp)
sm,pr,nt,B,R,a,rg=cmp.sm,cmp.pr,cmp.nt,cmp.B,cmp.R,cmp.a,cmp.rg
base=cmp.base
sys.path.insert(0,str(HERE.parent/'witness-profile'))
from guest_cpu import attach,collect
def sha(x):return hashlib.sha256(x).hexdigest()
def model(seed,ids,truth,ticks):
    # Independent byte-level construction, including exact USA generations:
    # ordinary guard transitions once each, one target FILE+external INDX
    # candidate per successful fsync. No writer trace supplies LCN/bytes.
    _,state,table,lcns,shape=pr.wrapped_inputs(seed,ids)
    m0=struct.unpack_from('<Q',seed,48)[0]*B
    mirror=struct.unpack_from('<Q',seed,56)[0]*B
    mft,_,_=pr.stream(seed,pr.decode(seed[m0:m0+R]),0x80)
    target=pr.decode(mft[ids[0]*R:(ids[0]+1)*R])
    runs,_,size=pr.mapping(target,0x80)
    assert size==len(truth)
    out=bytearray(seed)
    for v,l,n in runs:
        assert (v+n)*B<=len(truth);out[l*B:(l+n)*B]=truth[v*B:(v+n)*B]
    for t in ticks:state,info=pr.one(*state,ids[0],table,t)
    g0=seed[m0:m0+B];assert g0==seed[mirror:mirror+B]
    g1=a.guard(g0,True);g2=a.guard(g1,False)
    t,root,pages=state
    out[m0:m0+B]=g2;out[mirror:mirror+B]=g2
    p=shape['target_group_lcn']*B;out[p:p+B]=t
    p=shape['parent_group_lcn']*B;out[p:p+B]=root
    for l,page in zip(lcns,pages):out[l*B:(l+1)*B]=page
    return bytes(out),dict(index_blocks=len(lcns),selected_node=info['node'],guard_usa_before=struct.unpack_from('<H',g0,3*R+48)[0],
        guard_usa_after=struct.unpack_from('<H',g2,3*R+48)[0])
def effect(raw,ids):
    _,state,table,lcns,shape=pr.wrapped_inputs(raw,ids)
    target,root,pages=state;n=ids[0]
    t=pr.decode(target[(n%4)*R:(n%4+1)*R]);si,slen=pr.resident(t,0x10);fn,flen=pr.resident(t,0x30)
    key=t[fn:fn+flen];ident=pr.refkey(key);p=pr.decode(root[R:2*R]);off,size=pr.resident(p,0x90,a.I30)
    ref=n|(struct.unpack_from('<H',t,16)[0]<<48)
    (_,_,dup),keys,depth=pr.tree(p[off:off+size],pages,table,ref,ident,ident[0])
    def duplicate(x):return list(struct.unpack('<QQQQQQII',x))
    return dict(si=list(struct.unpack_from('<QQQQ',t,si)),filename=duplicate(key[8:64]),i30=duplicate(dup),
                keys=keys,depth=depth)
def guest(z,calls):
    source=(HERE.parent/'registered-sf'/'stock_cap_guest.c').read_text()
    def sub(a,b):
        nonlocal source
        assert source.count(a)==1,(a,source.count(a));source=source.replace(a,b)
    i=source.index(' else module("/rust_ntfs.ko",');j=source.index(' int entropy=',i)
    source=source[:i]+''' else module("/rust_ntfs.ko","standard_native_direct=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_grouped=1 standard_log_batch=1");
'''+source[j:]
    sub('calls=small?64:128','calls=small?'+str(calls)+':128')
    opts="standard_native_direct=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_grouped=1 standard_log_batch=1"
    sub('else module("/rust_ntfs.ko","'+opts+'");',
        'else module("/rust_ntfs.ko",access("/ordinary",F_OK)==0?(access("/ordinary-shadow",F_OK)==0?"'+opts+' standard_native_ordinary=1 ordinary_scope_shadow=1 direct_projection_shadow=1 direct_locator_shadow=1":"'+opts+' standard_native_ordinary=1"):access("/projection-shadow",F_OK)==0?"'+opts+' direct_projection_shadow=1":access("/shadow",F_OK)==0?"'+opts+' direct_locator_shadow=1":"'+opts+'");')
    sub('stock?"iocharset=utf8":"experimental_overwrite"','stock?"iocharset=utf8":access("/ordinary",F_OK)==0?"standard_native_ordinary":"standard_native_direct"')
    sub('stock?"ntfs3":"rustntfs"','stock?"ntfs3":access("/ordinary",F_OK)==0?"rntfsstdord":"rntfsdirectstd"')
    sub('int main(void){','''static void direct_log(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"DIRECT_WRITER_MOUNT ","DIRECT_WRITER_SUMMARY ","STANDARD_SUMMARY ","STANDARD_VALIDATION ","DIRECT_UNCLEAN_SHUTDOWN=","DIRECT_LOCATOR ","DIRECT_LOCATOR_SUMMARY ","DIRECT_PROJECTION_BIND ","DIRECT_PROJECTION_SUMMARY ","DIRECT_PROJECTION_DISAGREE ","DIRECT_ORDINARY_SCOPE ","DIRECT_ORDINARY_SUMMARY ","DIRECT_ORDINARY_DISAGREE "};
 for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){
  char *p=msgs;while((p=strstr(p,tags[k]))!=NULL){char *end=strchr(p,'\\n');ck(end!=NULL,"trace");printf("%.*s\\n",(int)(end-p),p);p=end+1;}
 }
}
static void verify_direct(void){
 static unsigned char a[65536],b[65536];
 int f=open("/mnt/stream.bin",O_RDONLY),g=open("/expected",O_RDONLY);
 ck(f>=0&&g>=0,"reopen target");
 for(size_t p=0;p<(16u<<20);p+=sizeof(a)){
  ck(read(f,a,sizeof(a))==(ssize_t)sizeof(a)&&read(g,b,sizeof(b))==(ssize_t)sizeof(b),"reopen bytes");
  ck(!memcmp(a,b,sizeof(a)),"reopen exact target");
 }
 ck(read(f,a,1)==0&&read(g,b,1)==0,"reopen EOF");
 ck(!close(f)&&!close(g),"reopen close");
 ck(!umount("/mnt"),"ordinary clean reopen unmount");
 direct_log();puts("DIRECT_REOPEN=PASS");stop(1);
}
int main(void){''')
    sub('int f=open("/mnt/stream.bin",O_RDWR);','if(access("/verify",F_OK)==0){verify_direct();return 0;}\n int f=open("/mnt/stream.bin",O_RDWR);')
    # replace only final reporting block; measured guest still identical
    # application work, no console IO in timed pwrite/fsync interval.
    i=source.index(' if(!stock){\n  int nr=klogctl');j=source.index(' stop(1);return 0;',i)
    source=source[:i]+' if(!stock)direct_log();\n'+source[j:]
    prefix,source=attach((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0],source)
    return sm.cc(z,'writer-guest',prefix+'\n'+source)
def kv(log,tag):
    found=re.findall(tag+r' ([^\r\n]+)',log);assert len(found)==1,(tag,found)
    return {k:int(v)for k,v in re.findall(r'(\w+)=(\d+)(?:\s|$)',found[0])}
def locator_oracle(raw,ids,log,calls,shadow):
    # Independent existing native tree walker, never candidate locator.
    _,state,table,lcns,_=pr.wrapped_inputs(raw,ids)
    _,info=pr.one(*state,ids[0],table,pr.TIMES[0])
    t=pr.decode(state[0][(ids[0]%4)*R:(ids[0]%4+1)*R])
    si,_=pr.resident(t,0x10);fn,_=pr.resident(t,0x30)
    node=info['node'];assert node>=0
    expected=dict(node=node,lcn=lcns[node],dup=info['dup_offset'],si=si+8,fn_dup=fn+8,
        keys=info['keys'],index=len(lcns),depth=info['depth'])
    found=kv(log,'DIRECT_LOCATOR');stats=kv(log,'DIRECT_LOCATOR_SUMMARY')
    assert all(found[k]==v for k,v in expected.items()),(found,expected)
    assert stats['local_calls']==calls and stats['shadow']==int(shadow)
    assert stats['shadow_calls']==(calls if shadow else 0)
    assert stats['locator_ns']==found['ns'] and found['bytes']>0
    assert (stats['local_ns']>0)==(calls>0)
    assert (stats['shadow_ns']>0)==(calls>0 and shadow)
    return dict(locator=found,summary=stats,independent=True)
def projection_oracle(seed,ids,wire,log,calls,shadow,preserved_updates=None):
    # Independent old native mapping and role scope. This is not a trace
    # inferred from the candidate's projected offsets/counters.
    m0=struct.unpack_from('<Q',seed,48)[0]*B
    mft,runs,_=pr.stream(seed,pr.decode(seed[m0:m0+R]),0x80)
    nr=len(mft)//R;assert nr*R==len(mft)
    def rec(n):return pr.decode(mft[n*R:(n+1)*R])
    def phys(n):
        pos=(n*R)//B
        found=[(l+pos-v)*B for v,l,k in runs if v<=pos<v+k]
        assert len(found)==1
        return found[0]
    subs={phys(3),phys(ids[0]),phys(ids[1])};assert len(subs)==3
    requests=[(0,512),(phys(ids[2]),B)]
    ctl,cr,_=pr.stream(seed,rec(ids[2]),0x80);assert len(cr)==1 and len(ctl)==38*B
    requests.append((cr[0][1]*B,len(ctl)))
    pending=None;subbed=0;spans=0
    for at in range(0,len(mft),B):
        off=phys(at//R);length=min(B,len(mft)-at)
        if pending and off==pending[0]+pending[1] and off not in subs:
            pending=(pending[0],pending[1]+length);continue
        if pending:requests.append(pending);spans+=1;pending=None
        if off in subs:subbed+=length
        else:pending=(off,length)
    if pending:requests.append(pending);spans+=1
    m,mb,_=pr.stream(seed,rec(0),0xb0);v,vb,_=pr.stream(seed,rec(6),0x80)
    assert len(mb)==len(vb)==1
    ml=(nr+7)//8;vl=(len(seed)//B+7)//8
    assert len(m)>=ml and len(v)>=vl
    requests.extend([(mb[0][1]*B,ml),(vb[0][1]*B,vl)])
    plan=cmp.independent_plan(seed,ids,wire)['rows'];pieces=0;observed=0
    for off,length in requests:
        end=off+length
        while off<end:
            hit=[(p,o,n)for p,o,n in plan if p<=off<p+n];assert len(hit)==1
            p,o,n=hit[0];take=min(end,p+n)-off
            assert seed[off:off+take]==wire[o+off-p:o+off-p+take]
            pieces+=1;observed+=take;off+=take
    scope=dict(records=nr,groups=(len(mft)+B-1)//B,raw=len(mft),substituted=subbed,mft_spans=spans,
        mbit=ml,vbit=vl,key=4096,observed=observed,pieces=pieces)
    bind=kv(log,'DIRECT_PROJECTION_BIND');st=kv(log,'DIRECT_PROJECTION_SUMMARY')
    assert all(bind[k]==v for k,v in scope.items()),(bind,scope)
    assert st['calls']==calls and st['shadow']==int(shadow)
    assert st['shadow_calls']==(calls if shadow else 0)
    assert st['observed']==observed*calls and st['pieces']==pieces*calls and st['substituted']==subbed*calls
    assert st['bytes']==(observed+subbed+4096)*calls
    if 'proof' in st:assert st['proof']==1 and st['preserved']==((calls+1 if calls else 0)if preserved_updates is None else preserved_updates)
    assert (st['ns']>0)==(calls>0) and (st['shadow_ns']>0)==(shadow and calls>0)
    old=kv(log,'STANDARD_VALIDATION')
    assert old['calls']==old['hits']==(calls if shadow else 0) and old['full']==0
    assert old['bytes']==(len(mft)+ml+vl+4096)*(calls if shadow else 0)
    assert 'DIRECT_PROJECTION_DISAGREE' not in log
    return dict(bind=bind,summary=st,old=old,scope=scope,independent=True)
def ordinary_oracle(seed,ids,wire,log,calls,shadow):
    # Independent actual physical scope, generated from native raw
    # descriptors and child pointers, not the candidate's output plan.
    m0=struct.unpack_from('<Q',seed,48)[0]*B
    mft,runs,_=pr.stream(seed,pr.decode(seed[m0:m0+R]),0x80)
    def rec(n):return pr.decode(mft[n*R:(n+1)*R])
    def phys(n):
        pos=n//4
        hit=[(l+pos-v)*B for v,l,k in runs if v<=pos<v+k];assert len(hit)==1
        return hit[0]
    requests=[(0,512)];groups=set()
    for n in (0,5,10,ids[0],ids[1],ids[2]):
        if n//4 in groups:continue
        groups.add(n//4);requests.append((phys(n),B))
    for n,kind in ((0,0xb0),(6,0x80),(1,0x80),(10,0x80),(ids[2],0x80)):
        native,rs,_=pr.stream(seed,rec(n),kind)
        pos=0
        for v,l,k in rs:
            if pos==len(native):break
            assert v*B==pos;take=min(k*B,len(native)-pos)
            requests.append((l*B,take));pos+=take
        assert pos==len(native)
    _,state,table,lcns,_=pr.wrapped_inputs(seed,ids);_,info=pr.one(*state,ids[0],table,pr.TIMES[0])
    _,root,pages=state;parent=pr.decode(root[R:2*R]);off,size=pr.resident(parent,0x90,a.I30)
    parents={}
    for node in range(-1,len(pages)):
        raw=parent[off:off+size]if node==-1 else pr.decode(pages[node]);h=16 if node==-1 else 24
        first,used,total,flags=struct.unpack_from('<IIII',raw,h)
        assert h+total==len(raw) and flags in (0,1)
        pos=h+first
        while pos<h+used:
            _,es,kl,fl,res=struct.unpack_from('<QHHHH',raw,pos)
            assert res==0 and fl<=3 and bool(fl&1)==bool(flags) and es>0 and pos+es<=h+used
            if fl&1:
                child=struct.unpack_from('<Q',raw,pos+es-8)[0]
                assert child<len(pages)and child not in parents;parents[child]=node
            if fl&2:assert pos+es==h+used
            pos+=es
    assert len(parents)==len(pages)
    path=[];node=info['node'];assert node>=0
    while node!=-1:
        assert node not in path and len(path)<8;path.append(node);node=parents[node]
    path.reverse();assert path and path[-1]==info['node']
    requests.extend((lcns[n]*B,B)for n in path)
    full=cmp.independent_plan(seed,ids,wire)['rows'];rows=[]
    for off,length in requests:
        end=off+length
        while off<end:
            hit=[(p,o,n)for p,o,n in full if p<=off<p+n];assert len(hit)==1
            p,o,n=hit[0];take=min(end,p+n)-off;at=o+off-p
            assert off%B==0 and seed[off:off+take]==wire[at:at+take]
            assert all(off>=p+n or p>=off+take for p,_,n in rows)
            rows.append((off,at,take));off+=take
    scope=dict(spans=len(rows),bytes=sum(r[2]for r in rows),pages=sum((r[2]+B-1)//B for r in rows),path=len(path))
    scope_sha=sha(b''.join(struct.pack('<QQQ',*row)for row in rows))
    bind=kv(log,'DIRECT_ORDINARY_SCOPE');st=kv(log,'DIRECT_ORDINARY_SUMMARY')
    got=re.findall(r'DIRECT_ORDINARY_SCOPE [^
]*sha=([0-9a-f]{64})',log)
    assert got==[scope_sha] and all(bind[k]==v for k,v in scope.items()),(bind,scope,scope_sha,got)
    assert st['calls']==calls and st['bytes']==calls*scope['bytes'] and st['pages']==calls*scope['pages']
    assert st['hot']+st['fallback']==st['pages'] and st['shadow']==int(shadow)
    assert st['shadow_calls']==(calls if shadow else 0) and (st['shadow_ns']>0)==(shadow and calls>0)
    assert (st['ns']>0)==(calls>0) and 'DIRECT_ORDINARY_DISAGREE' not in log
    return dict(bind=bind,summary=st,native_path=path,scope_sha256=scope_sha,independent=True)
def run(args):
    assert os.geteuid()!=0 and args.module.is_file()and not args.module.is_symlink() and 1<=args.calls<=64 and args.trials>0
    assert not args.second_session or (args.calls==1 and len(args.modes)==1 and args.modes[0] in ('road','local','shadow','project','project-shadow','ordinary','ordinary-shadow')), 'bounded two clean sessions'
    if 'baseline' in args.modes:
        assert args.baseline and args.baseline.is_file()and not args.baseline.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);ko=args.module.read_bytes();baseline=args.baseline.read_bytes()if args.baseline else None
    stock=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
    with tempfile.TemporaryDirectory(prefix='rntfs-direct-native-clean-')as tmp:
        z=Path(tmp);exe=guest(z,args.calls);native=sm.stock_init(z)
        vs,rs=rg.payload();v=vs[0];r=rs[:2048*B];truth=bytearray(v)
        for e in range(args.calls):
            p=B*(61+4*e if e<16 else 320+13*(e-16)if e<40 else 61+4*(e-40)if e<56 else 900+13*(e-56))
            truth[p:p+4*B]=sm.oracle.payload(e+1,4*B,True)
        truth=bytes(truth);rows=[]
        for density in args.density:
            d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            image=f['image'];seed=image.read_bytes();wire,_,_,_=base.bundle(image,f['ids'])
            plan=cmp.independent_plan(seed,f['ids'],wire);digest=hashlib.sha256(wire).digest()
            bitmap=nt.cli('ntfscat',str(image),'/$Bitmap');log0=nt.cli('ntfscat',str(image),'/$LogFile')
            before=sm.native_records(seed,f['ids']);assert set(log0)=={255}
            for trial in range(args.trials):
                order=list(args.modes);rot=(trial+(density=='dense'))%len(order)
                order=order[rot:]+order[:rot]
                for mode in order:
                    w=d/f'{mode}-{trial}';w.mkdir();im=w/'disk.img'
                    with im.open('wb')as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
                    assert im.read_bytes()==seed
                    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),
                        ('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
                    for flag in ('small','revisit','entropy'):entries.append((flag,0o100400,b'1',0,0))
                    local=mode in ('local','shadow','project','project-shadow','ordinary','ordinary-shadow');project=mode in ('project','project-shadow');ordinary=mode in ('ordinary','ordinary-shadow');ordinary_shadow=mode=='ordinary-shadow';roadko=baseline if mode=='baseline'else ko
                    if mode=='shadow':entries.append(('shadow',0o100400,b'1',0,0))
                    if mode=='project-shadow':entries.append(('projection-shadow',0o100400,b'1',0,0))
                    if ordinary:entries.extend([('ordinary',0o100400,b'1',0,0),
                        ('roadntfs-ordinary-contract',0o100400,b'ORDINARY-NTFS-L1',0,0)])
                    if ordinary_shadow:entries.append(('ordinary-shadow',0o100400,b'1',0,0))
                    entries+=stock if mode=='ntfs3'else [('rust_ntfs.ko',0o100400,roadko,0,0),
                        ('roadntfs-test-pin',0o100400,f['regpin'],0,0),('roadntfs-direct-pin',0o100400,digest,0,0),
                        ('roadntfs-direct-seed',0o100400,wire,0,0),('roadntfs-direct-rw-lab',0o100400,b'DIRECT-NTFS-LAB1',0,0)]
                    rd=w/'writer.gz';rd.write_bytes(rg.typed.newc(entries))
                    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                        fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
                    io=kv(log,'MATCH_RESULT')
                    measured=[tuple(map(int,m))for m in re.findall(r'MATCH_PW (\d+) (\d+) (\d+) (\d+)',log)]
                    fs=[int(t)for _,t in re.findall(r'MATCH_FS (\d+) (\d+)',log)]
                    assert [x[0]for x in measured]==list(range(args.calls))and len(fs)==args.calls
                    ticks=[tuple(x[2:4]) for x in measured];raw=im.read_bytes();now=sm.native_records(raw,f['ids'])
                    assert tuple(now[0][1][1:3])==ticks[-1]and now[1]==before[1]and now[0][0]==before[0][0]
                    e=effect(raw,f['ids'])
                    assert tuple(e['si'][1:3])==ticks[-1]
                    assert tuple(e['si'][i]for i in (0,3))==tuple(before[0][1][i]for i in (0,3))
                    assert e['filename']==e['i30'] and tuple(e['filename'][1:3])==ticks[-1]
                    assert e['filename'][4:]==[16777216,16777216,32,0]
                    counters=None;meta=None;reopen=None;locator=None;reopen_locator=None;projection=None;reopen_projection=None;ordinary_stats=None;reopen_ordinary=None
                    if mode!='ntfs3':
                        if local or (mode=='baseline' and 'DIRECT_LOCATOR ' in log):locator=locator_oracle(seed,f['ids'],log,args.calls,mode=='shadow' or ordinary_shadow)
                        if project or ordinary or (mode=='baseline' and 'DIRECT_PROJECTION_BIND ' in log):
                            projection=projection_oracle(seed,f['ids'],wire,log,0 if ordinary and not ordinary_shadow else args.calls+1,
                                mode=='project-shadow' or ordinary_shadow,preserved_updates=args.calls+2)
                        if ordinary:ordinary_stats=ordinary_oracle(seed,f['ids'],wire,log,args.calls+1,ordinary_shadow)
                        counters=kv(log,'DIRECT_WRITER_SUMMARY');old=kv(log,'STANDARD_SUMMARY')
                        assert old['batches']==args.calls and old['pages']==args.calls*4 and old['rc']==old['errors']==0,(old,counters)
                        assert counters['rc']==counters['dirty']==0 and counters['guard_transitions']==2
                        assert counters['metadata_pages']==2*(args.calls+2) and counters['checked_flushes']==args.calls+2
                        full_calls=0 if ordinary and not ordinary_shadow else args.calls+1
                        assert counters['calls']==full_calls and counters['bytes']==plan['payload']*full_calls
                        assert counters['pages']==plan['pages']*full_calls==counters['hot']+counters['fallback']
                        assert 'DIRECT_UNCLEAN_SHUTDOWN=' not in log
                        expected,meta=model(seed,f['ids'],truth,ticks)
                        if raw!=expected:
                            off=next(i for i,(x,y)in enumerate(zip(raw,expected))if x!=y)
                            raise ValueError(f'full independent native image mismatch at byte {off}')
                        assert e['filename']==e['i30'] and tuple(e['filename'][1:3])==ticks[-1]
                        assert nt.cli('ntfscat',str(im),'/$LogFile')==log0
                    else:
                        ctl=f['ranges'][2];assert raw[ctl:ctl+38*B]==seed[ctl:ctl+38*B]
                    for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap)]:
                        assert nt.cli('ntfscat',str(im),'/'+name)==val
                    native_rd=rg.typed.native_init(w,k,native,[truth,r]);rg.base.runvm(k,im,native_rd,readonly=True)
                    assert im.read_bytes()==raw
                    second=None;verify_truth=truth;verify_raw=raw
                    if mode!='ntfs3' and args.second_session:
                        # Reopen the already modified clean image using the
                        # same original external pins, then another ordinary
                        # write at a DIFFERENT location. No fault/cut or
                        # synthetic dirty input. Independent oracle advances
                        # actual current tags instead of resetting to seed.
                        rd2=w/'second.gz';rd2.write_bytes(rg.typed.newc(entries+[('pressure',0o100400,b'1',0,0)]))
                        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                            fcntl.flock(lk,fcntl.LOCK_EX);second_log=rg.base.runvm(k,im,rd2)
                        marks=[tuple(map(int,m))for m in re.findall(r'MATCH_PW (\d+) (\d+) (\d+) (\d+)',second_log)]
                        assert len(marks)==1 and marks[0][0]==0
                        cs=kv(second_log,'DIRECT_WRITER_SUMMARY');ms=kv(second_log,'DIRECT_WRITER_MOUNT')
                        assert ms['initial']==0 and cs['rc']==cs['dirty']==0 and cs['guard_transitions']==2
                        assert cs['metadata_pages']==6 and cs['checked_flushes']==3
                        verify_truth=bytearray(truth);verify_truth[32*B:36*B]=sm.oracle.payload(1,4*B,True);verify_truth=bytes(verify_truth)
                        verify_raw=im.read_bytes()
                        want,mm=model(raw,f['ids'],verify_truth,[tuple(marks[0][2:4])])
                        assert verify_raw==want and mm['guard_usa_before']==meta['guard_usa_after']
                        e2=effect(verify_raw,f['ids']);assert tuple(e2['si'][1:3])==tuple(marks[0][2:4]) and e2['filename']==e2['i30']
                        assert nt.cli('ntfscat',str(im),'/$LogFile')==log0
                        n2=rg.typed.native_init(w,k,native,[verify_truth,r]);rg.base.runvm(k,im,n2,readonly=True)
                        assert im.read_bytes()==verify_raw
                        second=dict(counters=cs,meta=mm,effect=e2,postimage_sha256=sha(verify_raw),exact_image=True,native_readonly=True)
                        if local:second['locator']=locator_oracle(raw,f['ids'],second_log,1,mode=='shadow' or ordinary_shadow)
                        if project or ordinary:second['projection']=projection_oracle(seed,f['ids'],wire,second_log,0 if ordinary and not ordinary_shadow else 2,
                            mode=='project-shadow' or ordinary_shadow,preserved_updates=3)
                        if ordinary:second['ordinary']=ordinary_oracle(seed,f['ids'],wire,second_log,2,ordinary_shadow)
                    if mode!='ntfs3':
                        verify=w/'verify.gz';verify.write_bytes(rg.typed.newc(entries+[('verify',0o100400,b'1',0,0),('expected',0o100400,verify_truth,0,0)]))
                        log2=rg.base.runvm(k,im,verify);assert 'DIRECT_REOPEN=PASS' in log2 and im.read_bytes()==verify_raw
                        reopen=kv(log2,'DIRECT_WRITER_SUMMARY');mount=kv(log2,'DIRECT_WRITER_MOUNT')
                        assert mount['initial']==0 and reopen['rc']==reopen['dirty']==reopen['metadata_pages']==reopen['guard_transitions']==0
                        if local:reopen_locator=locator_oracle(verify_raw,f['ids'],log2,0,mode=='shadow' or ordinary_shadow)
                        if project or ordinary:reopen_projection=projection_oracle(seed,f['ids'],wire,log2,0,mode=='project-shadow' or ordinary_shadow)
                        if ordinary:reopen_ordinary=ordinary_oracle(seed,f['ids'],wire,log2,0,ordinary_shadow)
                    cpu,block=collect(log)
                    row=dict(case=density,trial=trial+1,mode=mode,order=order,calls=args.calls,
                        exact_image=mode!='ntfs3',native_readonly=True,direct_reopen=mode!='ntfs3',
                        seed_sha256=sha(seed),postimage_sha256=sha(raw),module_sha256=sha(roadko if mode!='ntfs3'else stock[-1][2]),
                        guest_sha256=sha(exe),source_bytes=args.calls*4*B,pwrite_ns=[x[1]for x in measured],fsync_ns=fs,
                        effect=e,counters=counters,validation=kv(log,'STANDARD_VALIDATION')if mode!='ntfs3'else None,meta=meta,reopen=reopen,locator=locator,reopen_locator=reopen_locator,projection=projection,reopen_projection=reopen_projection,ordinary=ordinary_stats,reopen_ordinary=reopen_ordinary,second_session=second,cpu=cpu,block_ms=block,**io)
                    rows.append(row);print('DIRECT_NATIVE_ROW '+json.dumps(row),flush=True)
                    if args.output:args.output.write_text(json.dumps(rows,indent=2)+'\n')
        print(json.dumps(rows,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense'])
    p.add_argument('--baseline',type=Path);p.add_argument('--modes',nargs='+',choices=['road','ntfs3','baseline','local','shadow','project','project-shadow','ordinary','ordinary-shadow'],default=['road','ntfs3'])
    p.add_argument('--calls',type=int,default=64);p.add_argument('--trials',type=int,default=1)
    p.add_argument('--second-session',action='store_true');p.add_argument('--output',type=Path);run(p.parse_args())

