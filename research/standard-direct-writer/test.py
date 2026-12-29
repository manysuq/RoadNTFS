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
def guest(z,calls,cache_stress=False,trace_wave=False,fsync_every=1,scatter_workload=False,window_pages=2048,trace_budget=False):
    source=(HERE.parent/'registered-sf'/'stock_cap_guest.c').read_text()
    def sub(a,b):
        nonlocal source
        assert source.count(a)==1,(a,source.count(a));source=source.replace(a,b)
    i=source.index(' else module("/rust_ntfs.ko",');j=source.index(' int entropy=',i)
    source=source[:i]+''' else module("/rust_ntfs.ko","standard_native_direct=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_grouped=1 standard_log_batch=1");
'''+source[j:]
    sub('calls=small?64:128','calls=small?'+str(calls)+':128')
    sub('step=small?1:per?8:128','step=small?'+str(fsync_every)+':per?8:128')
    if calls>128:sub('#define C_MAX 128','#define C_MAX 256')
    if scatter_workload:
        sub('off_t pos=pressure?(off_t)(32+e*13)*B:revisit?(off_t)(e<16?61+4*e:e<40?320+13*(e-16):e<56?61+4*(e-40):900+13*(e-56))*B:\n    small?(off_t)(61+e*4)*B:(off_t)e*width;', 'off_t pos=(off_t)(32+13*((e*37)%256))*B; (void)pressure;(void)revisit;')

    opts="standard_native_direct=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_grouped=1 standard_log_batch=1"
    sub('else module("/rust_ntfs.ko","'+opts+'");',
        '''else {
 int ordinary=access("/ordinary",F_OK)==0;
 const char *shadow=access("/ordinary-shadow",F_OK)==0?" ordinary_scope_shadow=1 direct_projection_shadow=1 direct_locator_shadow=1":
    access("/projection-shadow",F_OK)==0?" direct_projection_shadow=1":access("/shadow",F_OK)==0?" direct_locator_shadow=1":"";
 char args[640];
 int n=snprintf(args,sizeof(args),"'''+opts.replace('s_window_pages=2048',f's_window_pages={window_pages}')+'''%s%s%s%s%s%s%s%s%s%s%s%s",ordinary?" standard_native_ordinary=1":"",
    access("/pair",F_OK)==0?" ordinary_pair_writeback=1":"",
    access("/bound",F_OK)==0?" ordinary_bound_prepare=1":"",
    access("/raw",F_OK)==0?" ordinary_raw_stamp=1":"",
    access("/wave",F_OK)==0?" ordinary_meta_wave=1":"",
    access("/compiled",F_OK)==0?" ordinary_compiled_stamp=1":"",
    access("/scatter",F_OK)==0?" ordinary_scatter_epochs=1":"",
    access("/cold-shadow",F_OK)==0?" ordinary_cold_policy=2":access("/cold",F_OK)==0?" ordinary_cold_policy=1":"",
    access("/read-window",F_OK)==0?" ordinary_capture_window=1":"",
    access("/native-meta",F_OK)==0?" ordinary_native_meta_txn=1":"",
    access("/owned-cohort",F_OK)==0?" ordinary_owned_cohort=1":"",shadow);
 ck(n>0&&n<(int)sizeof(args),"module flags");
 module("/rust_ntfs.ko",args);
}''')
    sub('stock?"iocharset=utf8":"experimental_overwrite"','stock?"iocharset=utf8":access("/ordinary",F_OK)==0?"standard_native_ordinary":"standard_native_direct"')
    sub('stock?"ntfs3":"rustntfs"','stock?"ntfs3":access("/ordinary",F_OK)==0?"rntfsstdord":"rntfsdirectstd"')
    sub('int main(void){','''static void direct_log(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"DIRECT_WRITER_MOUNT ","DIRECT_WRITER_SUMMARY ","STANDARD_SUMMARY ","STANDARD_VALIDATION ","DIRECT_UNCLEAN_SHUTDOWN=","DIRECT_LOCATOR ","DIRECT_LOCATOR_SUMMARY ","DIRECT_PROJECTION_BIND ","DIRECT_PROJECTION_SUMMARY ","DIRECT_PROJECTION_DISAGREE ","DIRECT_ORDINARY_SCOPE ","DIRECT_ORDINARY_SUMMARY ","DIRECT_ORDINARY_DISAGREE ","DIRECT_PAIR_SUMMARY ","DIRECT_BOUND_SUMMARY ","DIRECT_RAW_SUMMARY ","DIRECT_WAVE_SUMMARY ","DIRECT_COMPILED_SUMMARY ","DIRECT_SCATTER_SUMMARY ","STANDARD_WB ","ORDINARY_COST ","ORDINARY_COST_PHASE_0 ","ORDINARY_COST_PHASE_1 ","ORDINARY_COST_PHASE_2 ","DIRECT_NATIVE_META_SUMMARY ","DIRECT_OWNED_COHORT_SUMMARY "};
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
    if cache_stress:sub('if((e+1)%step==0){uint64_t t=ns();ck(!fsync(f),"fsync");last=ns();sy[nsync++]=last-t;}',
        'if((e+1)%step==0){uint64_t t=ns();ck(!fsync(f),"fsync");last=ns();sy[nsync++]=last-t;if(access("/cache-stress",F_OK)==0)ctl("/proc/sys/vm/drop_caches","3\\n");}')
    sub('int f=open("/mnt/stream.bin",O_RDWR);','if(access("/verify",F_OK)==0){verify_direct();return 0;}\n int f=open("/mnt/stream.bin",O_RDWR);')
    # replace only final reporting block; measured guest still identical
    # application work, no console IO in timed pwrite/fsync interval.
    i=source.index(' if(!stock){\n  int nr=klogctl');j=source.index(' stop(1);return 0;',i)
    source=source[:i]+' if(!stock)direct_log();\n'+source[j:]
    if trace_wave or trace_budget:
        sub('int main(void){', "static void wave_trace_start(void){\n ck(!mount(\"tracefs\",\"/trace\",\"tracefs\",0,NULL),\"tracefs\");\n ctl(\"/trace/tracing_on\",\"0\\n\");\n ctl(\"/trace/trace_clock\",\"global\\n\");\n ctl(\"/trace/buffer_size_kb\",\"4096\\n\");\n ctl(\"/trace/events/block/block_rq_issue/filter\",\"rwbs ~ \\\"*W*\\\" || rwbs ~ \\\"*F*\\\"\\n\");\n ctl(\"/trace/events/block/block_rq_complete/filter\",\"rwbs ~ \\\"*W*\\\" || rwbs ~ \\\"*F*\\\"\\n\");\n ctl(\"/trace/events/block/block_rq_issue/enable\",\"1\\n\");\n ctl(\"/trace/events/block/block_rq_complete/enable\",\"1\\n\");\n ctl(\"/trace/trace\",\"\\n\");\n ctl(\"/trace/tracing_on\",\"1\\n\");\n}\nstatic void wave_mark(const char *label,unsigned e){\n char text[64];int n=snprintf(text,sizeof(text),\"WAVE_EPOCH_%s=%u\\n\",label,e);\n ck(n>0&&n<(int)sizeof(text),\"trace marker\");\n ctl(\"/trace/trace_marker\",text);\n}\nstatic void wave_trace_stop(void){\n ctl(\"/trace/tracing_on\",\"0\\n\");\n int f=open(\"/trace/trace\",O_RDONLY);ck(f>=0,\"trace read\");char buf[4096];ssize_t n;\n puts(\"WAVE_BLOCK_TRACE_BEGIN\");\n while((n=read(f,buf,sizeof(buf)))>0)ck(fwrite(buf,1,n,stdout)==(size_t)n,\"trace print\");\n ck(n==0,\"trace EOF\");ck(!close(f),\"trace close\");\n puts(\"WAVE_BLOCK_TRACE_END\");\n ck(!umount(\"/trace\"),\"tracefs umount\");\n}\n"+'int main(void){')
        sub('struct io pre=used();uint64_t start=ns();last=start;','wave_trace_start();struct io pre=used();uint64_t start=ns();last=start;')
        sub(' for(unsigned e=0;e<calls;e++){\n  off_t pos=',' for(unsigned e=0;e<calls;e++){wave_mark("BEGIN",e);\n  off_t pos=')
        sub('last=ns();sy[nsync++]=last-t;','last=ns();sy[nsync++]=last-t;wave_mark("ACK",e);')
        sub('ck(!close(f)&&!umount("/mnt"),"ordinary drain");','wave_mark("DRAIN",calls/step);ck(!close(f)&&!umount("/mnt"),"ordinary drain");wave_trace_stop();' if trace_budget else 'ck(!close(f)&&!umount("/mnt"),"ordinary drain");wave_trace_stop();')
        if trace_budget:
            sub('wave_mark("BEGIN",e);','if(e%step==0)wave_mark("BEGIN",e/step);')
            sub('wave_mark("ACK",e);','wave_mark("ACK",e/step);')
    prefix,source=attach((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0],source)
    return sm.cc(z,'writer-guest',prefix+'\n'+source)
def kv(log,tag):
    found=re.findall(tag+r' ([^\r\n]+)',log);assert len(found)==1,(tag,found)
    return {k:int(v)for k,v in re.findall(r'(\w+)=(\d+)(?:\s|$)',found[0])}
def window_proof(m,plan,enabled):
    # Derive exactly which full pages fit in each INDEPENDENTLY decoded
    # native run. No window may cross a run or absorb its last <4 pages.
    wanted=pages=0
    if enabled:
        for _,_,n in plan['rows']:
            q,r=divmod(n//B,32)
            wanted+=q+int(r>=4);pages+=32*q+(r if r>=4 else 0)
        assert wanted>0
    if not enabled and 'windows' not in m:return None
    assert (m['windows'],m['window_pages'])==(wanted,pages)
    return dict(windows=wanted,pages=pages)
def pair_oracle(log,calls,enabled):
    if not enabled and 'DIRECT_PAIR_SUMMARY ' not in log:return None
    d=kv(log,'DIRECT_PAIR_SUMMARY');n=calls if enabled else 0
    assert d['enabled']==int(enabled) and d['epochs']==d['completed']==n and d['errors']==0,d
    assert d['submits']==d['waits']==2*n and d['pending_at_second']<=n,d
    for k in ('pin_ns','dirty_ns','submit_ns','join_ns','flush_ns'):
        assert (d[k]>0)==(n>0),(k,d)
    return d

def bound_oracle(log,calls,enabled,shadow):
    if not enabled and 'DIRECT_BOUND_SUMMARY ' not in log:return None
    d=kv(log,'DIRECT_BOUND_SUMMARY');n=calls if enabled else 0
    assert d['enabled']==int(enabled) and d['calls']==n,d
    for k in ('bytes','work','init_ns'):assert (d[k]>0)==enabled,(k,d)
    assert (d['ns']>0)==(n>0) and d['local_shadow_calls']==(n if shadow else 0),d
    assert (d['local_shadow_ns']>0)==(n>0 and shadow),d
    return d

def raw_oracle(log,calls,enabled,shadow):
    if not enabled and 'DIRECT_RAW_SUMMARY ' not in log:return None
    d=kv(log,'DIRECT_RAW_SUMMARY');n=calls if enabled else 0
    assert d['enabled']==int(enabled) and d['calls']==n,d
    for k in ('bytes','init_ns'):assert (d[k]>0)==enabled,(k,d)
    assert (d['ns']>0)==(n>0) and d['bound_shadow_calls']==(n if shadow else 0),d
    assert (d['bound_shadow_ns']>0)==(n>0 and shadow),d
    return d

def compiled_oracle(log,calls,enabled,shadow):
    if not enabled and 'DIRECT_COMPILED_SUMMARY ' not in log:return None
    d=kv(log,'DIRECT_COMPILED_SUMMARY');n=calls if enabled else 0
    assert d['enabled']==int(enabled) and d['calls']==n,d
    for k in ('bytes','init_ns'):assert (d[k]>0)==enabled,(k,d)
    assert (d['ns']>0)==(n>0) and d['raw_shadow_calls']==(n if shadow else 0),d
    assert (d['raw_shadow_ns']>0)==(n>0 and shadow),d
    return d

def native_meta_oracle(log,calls,enabled,shadow):
    if 'DIRECT_NATIVE_META_SUMMARY ' not in log:
        assert not enabled;return None
    d=kv(log,'DIRECT_NATIVE_META_SUMMARY')
    assert d['enabled']==int(enabled) and d['state']==d['aborts']==0,d
    n=(calls+2 if calls else 0) if enabled else 0
    assert d['prepares']==d['commits']==n and d['shadows']==(n if enabled and shadow else 0),d
    if enabled:
        assert d['engine']>0 and d['init_ns']>0 and d['resident']>=d['engine'],d
        assert (d['prepare_ns']>0)==(n>0) and (d['shadow_ns']>0)==bool(n and shadow)
        assert d['candidate']==d['future']==int(shadow) and d['locator']==d['legacy_pair']==d['old_proofs']==0,d
        if not shadow:assert d['resident']==d['engine']<d['legacy'],d
    else:assert d['engine']==d['init_ns']==d['prepare_ns']==d['shadow_ns']==0,d
    return d

def owned_cohort_oracle(log,calls,enabled,shadow,bundle_len):
    if 'DIRECT_OWNED_COHORT_SUMMARY ' not in log:
        assert not enabled;return None
    d=kv(log,'DIRECT_OWNED_COHORT_SUMMARY');n=(calls+2 if calls else 0)if enabled else 0
    assert d['enabled']==int(enabled) and d['state']==d['token']==d['shadow_state']==0,d
    assert d['mutable_alias']==int(not enabled),d
    if enabled:
        assert 0<d['owner_bytes']<d['copy_engine_bytes'],d
        assert d['shadow_engine']==(d['copy_engine_bytes'] if shadow else 0),d
        assert d['shadow_cohort']==(bundle_len if shadow else 0),d
        assert d['copy_prepares']==d['copy_commits']==(n if shadow else 0),d
        assert d['shadow_checks']==(5*n if shadow else 0),d
    else:assert d['owner_bytes']==d['shadow_engine']==d['shadow_cohort']==d['copy_prepares']==d['copy_commits']==d['shadow_checks']==0,d
    return d

def wave_oracle(log,calls,enabled):
    if not enabled and 'DIRECT_WAVE_SUMMARY ' not in log:return None
    d=kv(log,'DIRECT_WAVE_SUMMARY');n=calls if enabled else 0
    assert d['enabled']==int(enabled) and d['attempts']==n and d['errors']==0,d
    assert d['completed']+d['fallbacks']==n and d['submits']==d['waits']==2*d['completed'],d
    assert d['pending_at_second']<=d['completed'],d
    for k in ('pin_ns','copy_ns','submit_ns','join_ns','flush_ns'):
        assert (d[k]>0)==(d['completed']>0),(k,d)
    return d

def trace_wave_oracle(seed,ids,log,calls):
    # Independent native physical DATA/FILE/INDX/guard mapping, not
    # claims in the driver's own trace. Trace runs are proof-only.
    assert 1<=calls<=8
    clean=log.replace('\r','')
    found=re.findall(r'WAVE_BLOCK_TRACE_BEGIN\n(.*?)WAVE_BLOCK_TRACE_END',clean,re.S)
    assert len(found)==1
    trace=found[0]
    count=re.search(r'entries-in-buffer/entries-written:\s*(\d+)/(\d+)',trace)
    assert count and count[1]==count[2], 'trace must not drop events'
    g=struct.unpack_from('<Q',seed,48)[0]*B
    mirror=struct.unpack_from('<Q',seed,56)[0]*B
    mft,_,_=pr.stream(seed,pr.decode(seed[g:g+R]),0x80)
    target=pr.decode(mft[ids[0]*R:(ids[0]+1)*R]);runs,_,_=pr.mapping(target,0x80)
    _,state,up,lcns,shape=pr.wrapped_inputs(seed,ids)
    _,info=pr.one(*state,ids[0],up,pr.TIMES[0])
    def sectors(at):return set(range(at//512,at//512+8))
    file_sect=sectors(shape['target_group_lcn']*B)
    indx_sect=sectors(lcns[info['node']]*B)
    guard_sect=sectors(g)|sectors(mirror)
    rows=[];epoch=None;events=[]
    for line in trace.splitlines():
        mark=re.search(r'WAVE_EPOCH_(BEGIN|ACK)=(\d+)',line)
        if mark:
            kind,e=mark[1],int(mark[2])
            if kind=='BEGIN':
                assert epoch is None and e==len(rows),(e,len(rows))
                epoch=e;events=[]
                continue
            assert epoch==e and kind=='ACK'
            data_sect=set()
            for vcn in range(61+4*e,65+4*e):
                lcn=[l+vcn-v for v,l,n in runs if v<=vcn<v+n]
                assert len(lcn)==1
                data_sect|=sectors(lcn[0]*B)
            guards=guard_sect if e==0 else set()
            expected=data_sect|file_sect|indx_sect|guards
            assert len(expected)==48+len(guards),len(expected)
            writes={kind:[]for kind in ('issue','complete')}
            flush={kind:[]for kind in ('issue','complete')}
            for i,(ev,flags,at,n,line0)in enumerate(events):
                if n>0 and 'W' in flags:
                    ss=set(range(at,at+n));assert ss<=expected,(e,line0)
                    writes[ev].append((i,ss))
                elif n==0 and 'F' in flags:flush[ev].append(i)
            for ev in ('issue','complete'):
                assert set().union(*(ss for _,ss in writes[ev]))==expected,(e,ev,writes[ev])
                assert sum(len(ss)for _,ss in writes[ev])==len(expected),(e,ev,'duplicate write sectors')
                assert len(flush[ev])==(2 if e==0 else 1),(e,ev,flush[ev],events)
            def hits(kind,ss):return [i for i,area in writes[kind]if area&ss]
            fi=hits('issue',file_sect);ii=hits('issue',indx_sect)
            fc=hits('complete',file_sect);ic=hits('complete',indx_sect)
            di=hits('issue',data_sect);dc=hits('complete',data_sect)
            assert max(dc)<min(fi+ii),(e,'DATA incomplete before TIMES submit')
            assert max(fc+ic)<flush['issue'][-1]<flush['complete'][-1],(e,'shared completion/flush order')
            if e==0:
                gc=hits('complete',guards)
                assert max(gc)<flush['issue'][0]<flush['complete'][0]<min(di),(e,'dirty guard order')
            overlap=max(min(fi),min(ii))<min(fc+ic)
            rows.append(dict(epoch=e,metadata_file_issue=fi,metadata_indx_issue=ii,file_complete=fc,indx_complete=ic,
                flush_issue=flush['issue'],flush_complete=flush['complete'],data_issue=di,data_complete=dc,
                device_overlap=overlap,exact_sectors=len(expected)))
            epoch=None;events=[]
            continue
        if epoch is None:continue
        if 'block_rq_issue:' in line or 'block_rq_complete:' in line:
            m=re.search(r'block_rq_(issue|complete):\s+(\d+),(\d+)\s+(\S+).*?\)\s+(\d+)\s+\+\s+(\d+)\s+',line)
            assert m,line
            ev=m[1];flags=m[4];at=int(m[5]);n=int(m[6])
            if ev=='complete':
                err=re.search(r'\[(-?\d+)\]\s*$',line);assert err and err[1]=='0',line
            events.append((ev,flags,at,n,line))
    assert epoch is None and len(rows)==calls,(epoch,len(rows))
    return dict(calls=calls,trace_count=int(count[1]),device_overlap=sum(x['device_overlap']for x in rows),
        raw_file_sector=min(file_sect),raw_indx_sector=min(indx_sect),epochs=rows,trace=trace)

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
    got=re.findall(r'DIRECT_ORDINARY_SCOPE .*sha=([0-9a-f]{64})',log)
    assert got==[scope_sha] and all(bind[k]==v for k,v in scope.items()),(bind,scope,scope_sha,got)
    assert st['calls']==calls and st['bytes']==calls*scope['bytes'] and st['pages']==calls*scope['pages']
    assert st['hot']+st['fallback']==st['pages'] and st['shadow']==int(shadow)
    assert st['shadow_calls']==(calls if shadow else 0) and (st['shadow_ns']>0)==(shadow and calls>0)
    assert (st['ns']>0)==(calls>0) and 'DIRECT_ORDINARY_DISAGREE' not in log
    return dict(bind=bind,summary=st,native_path=path,scope_sha256=scope_sha,independent=True)
def position(e,scatter_workload):
    return 32+13*((e*37)%256) if scatter_workload else (61+4*e if e<16 else 320+13*(e-16)if e<40 else 61+4*(e-40)if e<56 else 900+13*(e-56))

def batch_plan(args,scatter):
    plans=[];published=-1
    for first in range(0,args.calls,args.fsync_every):
        owners={v:e for e in range(first,first+args.fsync_every) for v in range(position(e,args.scatter_workload),position(e,args.scatter_workload)+4)}
        assert len(owners)==args.fsync_every*4,'each selected page belongs to exactly one pwrite'
        pages=[];members=0;slots=0;prev=None
        def finish():
            nonlocal published,pages,members,slots,prev
            if pages:
                published=max(published,max(owners[v]for v in pages))
                plans.append((len(pages),members,published))
            pages=[];members=0;slots=0;prev=None
        for v in sorted(owners):
            contiguous=prev is not None and v==prev+1
            adjacent=contiguous and slots<32
            if len(pages)==args.window_pages or (pages and not contiguous and not scatter) or (not adjacent and members==128):
                finish();adjacent=False
            if adjacent:slots+=1
            else:members+=1;slots=1
            pages.append(v);prev=v
            if len(pages)==args.window_pages:finish()
        finish()
    return plans

def scatter_oracle(log,plan,enabled):
    if 'DIRECT_SCATTER_SUMMARY ' not in log:
        assert not enabled
        return None
    d=kv(log,'DIRECT_SCATTER_SUMMARY')
    got=[tuple(map(int,m))for m in re.findall(r'STANDARD_WB batch=(\d+) pages=(\d+) members=(\d+)',log)]
    assert got==[(i+1,p,n)for i,(p,n,_)in enumerate(plan)],(got,plan)
    assert d['enabled']==int(enabled) and d['max_pages']==max((p for p,_,_ in plan),default=0)
    assert d['max_members']==max((n for _,n,_ in plan),default=0)
    return dict(summary=d,batches=got,expected=plan)

def run(args):
    assert os.geteuid()!=0 and args.module.is_file()and not args.module.is_symlink() and 1<=args.calls<=(256 if args.scatter_workload else 64) and args.trials>0
    assert 1<=args.fsync_every<=args.calls and args.calls%args.fsync_every==0
    assert 1<=args.window_pages<=2048
    assert args.scatter_workload or (args.fsync_every==1 and args.window_pages==2048)
    assert not(args.scatter_workload and (args.cache_stress or args.trace_wave or args.second_session))
    assert not args.trace_wave or (args.calls<=8 and args.modes in (['ordinary-wave-shadow'],['ordinary-compiled-wave-shadow']) and not args.second_session), 'wave trace proof only'
    assert not args.cache_stress or (args.calls<=8 and args.modes in (['ordinary-wave-shadow'],['ordinary-compiled-wave-shadow'],['ordinary-scatter-compiled-wave-typed-shadow'],['ordinary-scatter-compiled-wave-typed-owned-shadow'])), 'cache stress proof, not matched timing'
    assert not args.second_session or (args.calls==1 and len(args.modes)==1 and args.modes[0] in ('road','local','shadow','project','project-shadow','ordinary','ordinary-shadow','ordinary-pair','ordinary-pair-shadow','ordinary-bound','ordinary-bound-shadow','ordinary-bound-pair','ordinary-bound-pair-shadow','ordinary-raw','ordinary-raw-shadow','ordinary-raw-pair','ordinary-raw-pair-shadow','ordinary-wave','ordinary-wave-shadow','ordinary-compiled-wave','ordinary-compiled-wave-shadow','ordinary-compiled-pair','ordinary-compiled-pair-shadow','ordinary-scatter','ordinary-scatter-shadow','ordinary-scatter-cold','ordinary-scatter-cold-shadow','ordinary-scatter-compiled-wave','ordinary-scatter-compiled-wave-shadow','ordinary-scatter-window','ordinary-scatter-window-shadow','ordinary-scatter-compiled-wave-typed','ordinary-scatter-compiled-wave-typed-shadow','ordinary-scatter-compiled-wave-typed-owned','ordinary-scatter-compiled-wave-typed-owned-shadow')), 'bounded two clean sessions'
    assert not args.trace_budget or (args.calls<=8 and args.scatter_workload and args.fsync_every in (1,4) and args.modes in (['ordinary-scatter-compiled-wave','ntfs3'],['ordinary-scatter-compiled-wave-typed','ntfs3'],['ordinary-scatter-compiled-wave','ordinary-scatter-compiled-wave-typed'],['ordinary-scatter-compiled-wave','ordinary-scatter-compiled-wave-typed','ordinary-scatter-compiled-wave-typed-owned']) and not (args.cache_stress or args.trace_wave or args.second_session)), 'matched phase-only trace proof'
    if 'baseline' in args.modes or 'ordinary-scatter-compiled-wave-reference' in args.modes:
        assert args.baseline and args.baseline.is_file()and not args.baseline.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);ko=args.module.read_bytes();baseline=args.baseline.read_bytes()if args.baseline else None
    stock=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
    with tempfile.TemporaryDirectory(prefix='rntfs-direct-native-clean-')as tmp:
        z=Path(tmp);exe=guest(z,args.calls,args.cache_stress,args.trace_wave,args.fsync_every,args.scatter_workload,args.window_pages,args.trace_budget);native=sm.stock_init(z)
        vs,rs=rg.payload();v=vs[0];r=rs[:2048*B];truth=bytearray(v)
        for e in range(args.calls):
            p=B*position(e,args.scatter_workload)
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
                    ordinary=mode.startswith('ordinary')
                    local=ordinary or mode in ('local','shadow','project','project-shadow')
                    project=mode in ('project','project-shadow')
                    ordinary_shadow=ordinary and mode.endswith('-shadow')
                    scatter=mode.startswith('ordinary-scatter')
                    cold_policy=2 if mode=='ordinary-scatter-cold-shadow' else int(mode=='ordinary-scatter-cold')
                    pair=ordinary and (scatter or '-pair' in mode or '-wave' in mode)
                    bound=ordinary and (scatter or '-bound' in mode or '-raw' in mode or '-compiled' in mode or '-wave' in mode)
                    raw_stamp=ordinary and (scatter or '-raw' in mode or '-compiled' in mode or '-wave' in mode)
                    wave=ordinary and '-wave' in mode
                    compiled=ordinary and '-compiled' in mode
                    native_meta=ordinary and '-typed' in mode
                    owned_cohort=native_meta and '-owned' in mode
                    roadko=baseline if mode in ('baseline','ordinary-scatter-compiled-wave-reference') else ko
                    if mode=='shadow':entries.append(('shadow',0o100400,b'1',0,0))
                    if mode=='project-shadow':entries.append(('projection-shadow',0o100400,b'1',0,0))
                    if ordinary:entries.extend([('ordinary',0o100400,b'1',0,0),
                        ('roadntfs-ordinary-contract',0o100400,b'ORDINARY-NTFS-L1',0,0)])
                    if ordinary_shadow:entries.append(('ordinary-shadow',0o100400,b'1',0,0))
                    if pair:entries.append(('pair',0o100400,b'1',0,0))
                    if bound:entries.append(('bound',0o100400,b'1',0,0))
                    if raw_stamp:entries.append(('raw',0o100400,b'1',0,0))
                    if wave:entries.append(('wave',0o100400,b'1',0,0))
                    if compiled:entries.append(('compiled',0o100400,b'1',0,0))
                    if native_meta:entries.append(('native-meta',0o100400,b'1',0,0))
                    if owned_cohort:entries.append(('owned-cohort',0o100400,b'1',0,0))
                    read_window=mode in ('ordinary-scatter-window','ordinary-scatter-window-shadow')
                    if read_window:entries.append(('read-window',0o100400,b'1',0,0))
                    if cold_policy:entries.append(('cold-shadow' if cold_policy==2 else 'cold',0o100400,b'1',0,0))
                    if scatter:entries.append(('scatter',0o100400,b'1',0,0))
                    if args.cache_stress:entries.append(('cache-stress',0o100400,b'1',0,0))
                    if args.trace_wave or args.trace_budget:entries.append(('trace',0o40755,b'',0,0))
                    entries+=stock if mode=='ntfs3'else [('rust_ntfs.ko',0o100400,roadko,0,0),
                        ('roadntfs-test-pin',0o100400,f['regpin'],0,0),('roadntfs-direct-pin',0o100400,digest,0,0),
                        ('roadntfs-direct-seed',0o100400,wire,0,0),('roadntfs-direct-rw-lab',0o100400,b'DIRECT-NTFS-LAB1',0,0)]
                    rd=w/'writer.gz';rd.write_bytes(rg.typed.newc(entries))
                    def guest_run(initrd,stage_name,readonly=False,timed=False):
                        try:
                            if timed:
                                with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                                    fcntl.flock(lk,fcntl.LOCK_EX)
                                    return rg.base.runvm(k,im,initrd,readonly=readonly)
                            return rg.base.runvm(k,im,initrd,readonly=readonly)
                        except RuntimeError as error:
                            # Never fabricate/replace a missing timing or waive an
                            # oracle failure. Optional matrix continuation records
                            # the exact timed-out arm and stage without speed values.
                            if not args.continue_vm_timeout or str(error)!='VM timeout':raise
                            failed=dict(case=density,trial=trial+1,mode=mode,order=order,calls=args.calls,
                                status='vm_timeout',stage=stage_name,seed_sha256=sha(seed),
                                module_sha256=sha(roadko if mode!='ntfs3'else stock[-1][2]),
                                guest_sha256=sha(exe))
                            rows.append(failed);print('DIRECT_NATIVE_TIMEOUT '+json.dumps(failed),flush=True)
                            if args.output:args.output.write_text(json.dumps(rows,indent=2)+'\n')
                            return None
                    log=guest_run(rd,'timed_guest',timed=True)
                    if log is None:continue
                    io=kv(log,'MATCH_RESULT')
                    measured=[tuple(map(int,m))for m in re.findall(r'MATCH_PW (\d+) (\d+) (\d+) (\d+)',log)]
                    fs=[int(t)for _,t in re.findall(r'MATCH_FS (\d+) (\d+)',log)]
                    assert [x[0]for x in measured]==list(range(args.calls))and len(fs)==args.calls//args.fsync_every
                    ticks=[tuple(x[2:4]) for x in measured];raw=im.read_bytes();now=sm.native_records(raw,f['ids'])
                    assert tuple(now[0][1][1:3])==ticks[-1]and now[1]==before[1]and now[0][0]==before[0][0]
                    e=effect(raw,f['ids'])
                    assert tuple(e['si'][1:3])==ticks[-1]
                    assert tuple(e['si'][i]for i in (0,3))==tuple(before[0][1][i]for i in (0,3))
                    assert e['filename']==e['i30'] and tuple(e['filename'][1:3])==ticks[-1]
                    assert e['filename'][4:]==[16777216,16777216,32,0]
                    plan_batches=batch_plan(args,scatter) if mode!='ntfs3'else [];nb=len(plan_batches)
                    cold_gate=None;reopen_cold=None;win=None;win_reopen=None
                    if mode!='ntfs3':
                        m=kv(log,'DIRECT_WRITER_MOUNT')
                        win=window_proof(m,plan,read_window)
                        if cold_policy or 'cold_policy' in m:
                            assert m['cold_policy']==cold_policy and m['cold_match']==int(bool(cold_policy))
                            cold_gate={k:m[k] for k in ('capture_ns','ns','cold_policy','cold_match')}
                    scatter_stats=None;reopen_scatter=None
                    counters=None;meta=None;reopen=None;locator=None;reopen_locator=None;projection=None;reopen_projection=None;ordinary_stats=None;reopen_ordinary=None;pair_stats=None;reopen_pair=None;bound_stats=None;reopen_bound=None;raw_stats=None;reopen_raw=None;wave_stats=None;reopen_wave=None;compiled_stats=None;reopen_compiled=None;native_stats=None;reopen_native=None;owned_stats=None;reopen_owned=None
                    if mode!='ntfs3':
                        if local or (mode=='baseline' and 'DIRECT_LOCATOR ' in log):locator=locator_oracle(seed,f['ids'],log,nb,mode=='shadow' or ordinary_shadow)
                        if project or ordinary or (mode=='baseline' and 'DIRECT_PROJECTION_BIND ' in log):
                            projection=projection_oracle(seed,f['ids'],wire,log,0 if ordinary and not ordinary_shadow else nb+1,
                                mode=='project-shadow' or ordinary_shadow,preserved_updates=nb+2)
                        if ordinary:ordinary_stats=ordinary_oracle(seed,f['ids'],wire,log,nb+1,ordinary_shadow)
                        native_stats=native_meta_oracle(log,nb,native_meta,ordinary_shadow)
                        owned_stats=owned_cohort_oracle(log,nb,owned_cohort,ordinary_shadow,len(wire))
                        if not native_meta:compiled_stats=compiled_oracle(log,nb,compiled,ordinary_shadow)
                        wave_stats=wave_oracle(log,nb,wave)
                        pair_stats=pair_oracle(log,wave_stats['fallbacks'] if wave else nb,pair)
                        if not native_meta:
                            bound_stats=bound_oracle(log,nb,bound,ordinary_shadow)
                            raw_stats=raw_oracle(log,nb,raw_stamp,ordinary_shadow)
                        counters=kv(log,'DIRECT_WRITER_SUMMARY');old=kv(log,'STANDARD_SUMMARY')
                        assert old['batches']==nb and old['pages']==args.calls*4 and old['members']==sum(n for _,n,_ in plan_batches) and old['rc']==old['errors']==0,(old,counters)
                        assert counters['rc']==counters['dirty']==0 and counters['guard_transitions']==2
                        assert counters['metadata_pages']==2*(nb+2) and counters['checked_flushes']==nb+2
                        full_calls=0 if ordinary and not ordinary_shadow else nb+1
                        assert counters['calls']==full_calls and counters['bytes']==plan['payload']*full_calls
                        assert counters['pages']==plan['pages']*full_calls==counters['hot']+counters['fallback']
                        assert 'DIRECT_UNCLEAN_SHUTDOWN=' not in log
                        scatter_stats=scatter_oracle(log,plan_batches,scatter)
                        assert io['cold_write_sectors']==args.calls*4*8+2*(nb+2)*8 and io['cold_flush']==nb+2,(io,plan_batches)
                        expected,meta=model(seed,f['ids'],truth,[ticks[e]for _,_,e in plan_batches])
                        if raw!=expected:
                            off=next(i for i,(x,y)in enumerate(zip(raw,expected))if x!=y)
                            raise ValueError(f'full independent native image mismatch at byte {off}')
                        assert e['filename']==e['i30'] and tuple(e['filename'][1:3])==ticks[-1]
                        assert nt.cli('ntfscat',str(im),'/$LogFile')==log0
                    else:
                        ctl=f['ranges'][2];assert raw[ctl:ctl+38*B]==seed[ctl:ctl+38*B]
                    for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap)]:
                        assert nt.cli('ntfscat',str(im),'/'+name)==val
                    native_rd=rg.typed.native_init(w,k,native,[truth,r])
                    if guest_run(native_rd,'native_reopen',readonly=True) is None:continue
                    assert im.read_bytes()==raw
                    second=None;verify_truth=truth;verify_raw=raw
                    if mode!='ntfs3' and args.second_session:
                        # Reopen the already modified clean image using the
                        # same original external pins, then another ordinary
                        # write at a DIFFERENT location. No fault/cut or
                        # synthetic dirty input. Independent oracle advances
                        # actual current tags instead of resetting to seed.
                        rd2=w/'second.gz';rd2.write_bytes(rg.typed.newc(entries+[('pressure',0o100400,b'1',0,0)]))
                        second_log=guest_run(rd2,'second_session',timed=True)
                        if second_log is None:continue
                        marks=[tuple(map(int,m))for m in re.findall(r'MATCH_PW (\d+) (\d+) (\d+) (\d+)',second_log)]
                        assert len(marks)==1 and marks[0][0]==0
                        cs=kv(second_log,'DIRECT_WRITER_SUMMARY');ms=kv(second_log,'DIRECT_WRITER_MOUNT')
                        window_proof(ms,plan,read_window)
                        if cold_policy:assert ms['cold_policy']==cold_policy and ms['cold_match']==0
                        assert ms['initial']==0 and cs['rc']==cs['dirty']==0 and cs['guard_transitions']==2
                        assert cs['metadata_pages']==6 and cs['checked_flushes']==3
                        verify_truth=bytearray(truth);verify_truth[32*B:36*B]=sm.oracle.payload(1,4*B,True);verify_truth=bytes(verify_truth)
                        verify_raw=im.read_bytes()
                        want,mm=model(raw,f['ids'],verify_truth,[tuple(marks[0][2:4])])
                        assert verify_raw==want and mm['guard_usa_before']==meta['guard_usa_after']
                        e2=effect(verify_raw,f['ids']);assert tuple(e2['si'][1:3])==tuple(marks[0][2:4]) and e2['filename']==e2['i30']
                        assert nt.cli('ntfscat',str(im),'/$LogFile')==log0
                        n2=rg.typed.native_init(w,k,native,[verify_truth,r])
                        if guest_run(n2,'second_native_reopen',readonly=True) is None:continue
                        assert im.read_bytes()==verify_raw
                        second=dict(counters=cs,meta=mm,effect=e2,postimage_sha256=sha(verify_raw),exact_image=True,native_readonly=True)
                        if local:second['locator']=locator_oracle(raw,f['ids'],second_log,1,mode=='shadow' or ordinary_shadow)
                        if project or ordinary:second['projection']=projection_oracle(seed,f['ids'],wire,second_log,0 if ordinary and not ordinary_shadow else 2,
                            mode=='project-shadow' or ordinary_shadow,preserved_updates=3)
                        if ordinary:second['ordinary']=ordinary_oracle(seed,f['ids'],wire,second_log,2,ordinary_shadow)
                        second['scatter']=scatter_oracle(second_log,[(4,1,0)],scatter)
                        second['native_meta']=native_meta_oracle(second_log,1,native_meta,ordinary_shadow)
                        second['owned_cohort']=owned_cohort_oracle(second_log,1,owned_cohort,ordinary_shadow,len(wire))
                        if not native_meta:second['compiled']=compiled_oracle(second_log,1,compiled,ordinary_shadow)
                        second['wave']=wave_oracle(second_log,1,wave)
                        second['pair']=pair_oracle(second_log,second['wave']['fallbacks'] if wave else 1,pair)
                        if not native_meta:
                            second['bound']=bound_oracle(second_log,1,bound,ordinary_shadow)
                            second['raw_stamp']=raw_oracle(second_log,1,raw_stamp,ordinary_shadow)
                    if mode!='ntfs3':
                        verify=w/'verify.gz';verify.write_bytes(rg.typed.newc(entries+[('verify',0o100400,b'1',0,0),('expected',0o100400,verify_truth,0,0)]))
                        log2=guest_run(verify,'direct_reopen')
                        if log2 is None:continue
                        assert 'DIRECT_REOPEN=PASS' in log2 and im.read_bytes()==verify_raw
                        reopen=kv(log2,'DIRECT_WRITER_SUMMARY');mount=kv(log2,'DIRECT_WRITER_MOUNT')
                        win_reopen=window_proof(mount,plan,read_window)
                        if cold_policy or 'cold_policy' in mount:
                            assert mount['cold_policy']==cold_policy and mount['cold_match']==0
                            reopen_cold={k:mount[k] for k in ('capture_ns','ns','cold_policy','cold_match')}
                        assert mount['initial']==0 and reopen['rc']==reopen['dirty']==reopen['metadata_pages']==reopen['guard_transitions']==0
                        if local:reopen_locator=locator_oracle(verify_raw,f['ids'],log2,0,mode=='shadow' or ordinary_shadow)
                        if project or ordinary:reopen_projection=projection_oracle(seed,f['ids'],wire,log2,0,mode=='project-shadow' or ordinary_shadow)
                        if ordinary:reopen_ordinary=ordinary_oracle(seed,f['ids'],wire,log2,0,ordinary_shadow)
                        reopen_scatter=scatter_oracle(log2,[],scatter)
                        reopen_native=native_meta_oracle(log2,0,native_meta,ordinary_shadow)
                        reopen_owned=owned_cohort_oracle(log2,0,owned_cohort,ordinary_shadow,len(wire))
                        if not native_meta:reopen_compiled=compiled_oracle(log2,0,compiled,ordinary_shadow)
                        reopen_wave=wave_oracle(log2,0,wave)
                        reopen_pair=pair_oracle(log2,0,pair)
                        if not native_meta:
                            reopen_bound=bound_oracle(log2,0,bound,ordinary_shadow)
                            reopen_raw=raw_oracle(log2,0,raw_stamp,ordinary_shadow)
                    if (args.trace_wave or args.trace_budget) and args.output:
                        evidence=args.output.with_name(args.output.stem+f'-{density}-{trial+1}-{mode}.trace.log')
                        evidence.write_text(log)
                    wave_trace=trace_wave_oracle(seed,f['ids'],log,args.calls) if args.trace_wave else None
                    phases=None;budget_trace=None
                    if mode!='ntfs3' and 'ORDINARY_COST ' in log:
                        phases=kv(log,'ORDINARY_COST');phases['metadata']=[kv(log,f'ORDINARY_COST_PHASE_{i}') for i in range(3)]
                        assert phases['epochs']==nb
                        assert sum(x['prepare_ns'] for x in phases['metadata'])==counters['prepare_ns']
                        assert sum(x['apply_ns'] for x in phases['metadata'])==counters['metadata_ns']
                        assert sum(phases[k] for k in ('scope_ns','map_ns','guard_ns','stamp_ns','data_ns','times_ns'))<=phases['total_ns']
                        assert all(sum(x[k] for k in ('pre_ns','transport_ns','flush_ns','post_ns'))<=x['apply_ns'] for x in phases['metadata'])
                    if args.trace_budget:
                        spec=importlib.util.spec_from_file_location('budget_trace',HERE.parent/'standard-ordinary-cost'/'trace.py')
                        btrace=importlib.util.module_from_spec(spec);spec.loader.exec_module(btrace)
                        budget_trace=btrace.analyze(sys.modules[__name__],seed,f['ids'],log,args.calls,args.fsync_every,mode!='ntfs3')
                    cpu,block=collect(log)
                    row=dict(case=density,trial=trial+1,mode=mode,order=order,calls=args.calls,status='verified',fsync_calls=len(fs),scatter_workload=args.scatter_workload,window_pages=args.window_pages,scatter=scatter_stats,reopen_scatter=reopen_scatter,
                        exact_image=mode!='ntfs3',native_readonly=True,direct_reopen=mode!='ntfs3',
                        seed_sha256=sha(seed),postimage_sha256=sha(raw),module_sha256=sha(roadko if mode!='ntfs3'else stock[-1][2]),
                        guest_sha256=sha(exe),source_bytes=args.calls*4*B,pwrite_ns=[x[1]for x in measured],fsync_ns=fs,
                        effect=e,counters=counters,validation=kv(log,'STANDARD_VALIDATION')if mode!='ntfs3'else None,meta=meta,reopen=reopen,locator=locator,reopen_locator=reopen_locator,projection=projection,reopen_projection=reopen_projection,ordinary=ordinary_stats,reopen_ordinary=reopen_ordinary,pair=pair_stats,reopen_pair=reopen_pair,bound=bound_stats,reopen_bound=reopen_bound,raw_stamp=raw_stats,reopen_raw_stamp=reopen_raw,wave=wave_stats,reopen_wave=reopen_wave,compiled=compiled_stats,reopen_compiled=reopen_compiled,native_meta=native_stats,reopen_native=reopen_native,owned_cohort=owned_stats,reopen_owned=reopen_owned,wave_trace=wave_trace,phase_budget=phases,budget_trace=budget_trace,cache_stress=args.cache_stress,cold_gate=cold_gate,reopen_cold=reopen_cold,read_window=win,reopen_window=win_reopen,second_session=second,cpu=cpu,block_ms=block,**io)
                    rows.append(row);print('DIRECT_NATIVE_ROW '+json.dumps(row),flush=True)
                    if args.output:args.output.write_text(json.dumps(rows,indent=2)+'\n')
        print(json.dumps(rows,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense'])
    p.add_argument('--baseline',type=Path);p.add_argument('--modes',nargs='+',choices=['road','ntfs3','baseline','local','shadow','project','project-shadow','ordinary','ordinary-shadow','ordinary-pair','ordinary-pair-shadow','ordinary-bound','ordinary-bound-shadow','ordinary-bound-pair','ordinary-bound-pair-shadow','ordinary-raw','ordinary-raw-shadow','ordinary-raw-pair','ordinary-raw-pair-shadow','ordinary-wave','ordinary-wave-shadow','ordinary-compiled-wave','ordinary-compiled-wave-shadow','ordinary-compiled-pair','ordinary-compiled-pair-shadow','ordinary-scatter','ordinary-scatter-shadow','ordinary-scatter-cold','ordinary-scatter-cold-shadow','ordinary-scatter-compiled-wave','ordinary-scatter-compiled-wave-shadow','ordinary-scatter-window','ordinary-scatter-window-shadow','ordinary-scatter-compiled-wave-reference','ordinary-scatter-compiled-wave-typed','ordinary-scatter-compiled-wave-typed-shadow','ordinary-scatter-compiled-wave-typed-owned','ordinary-scatter-compiled-wave-typed-owned-shadow'],default=['road','ntfs3'])
    p.add_argument('--scatter-workload',action='store_true');p.add_argument('--fsync-every',type=int,default=1);p.add_argument('--window-pages',type=int,default=2048);p.add_argument('--calls',type=int,default=64);p.add_argument('--trials',type=int,default=1)
    p.add_argument('--trace-wave',action='store_true',help='trace real block request issue/complete ordering for small proof workload')
    p.add_argument('--trace-budget',action='store_true',help='matched ordinary/stock request trace, separate proof only, <=8 writes')
    p.add_argument('--cache-stress',action='store_true',help='evict clean guest caches between successful fsyncs, proof only')
    p.add_argument('--continue-vm-timeout',action='store_true',help='record timed-out arm and continue; no performance value for that arm')
    p.add_argument('--second-session',action='store_true');p.add_argument('--output',type=Path);run(p.parse_args())

