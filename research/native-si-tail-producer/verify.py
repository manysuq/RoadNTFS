#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent full wire, selected-root and synthetic 512-byte cut oracle.
No disk device, no filesystem mount, no native Windows replay.
"""
import argparse,collections,hashlib,io,json,struct,subprocess,tempfile,types
from pathlib import Path
HERE=Path(__file__).resolve().parent
R0=HERE.parent/'native-live-si-reference'/'oracle.py'
o=types.ModuleType('native_ref');o.__file__=str(R0);exec(compile(R0.read_bytes(),str(R0),'exec'),o.__dict__)
P=4096
def req(v,m):
    if not v:raise ValueError(m)
def h(b):return hashlib.sha256(b).hexdigest()
def get(b,x,fmt):return struct.unpack_from('<'+fmt,b,x)[0]
def put(b,x,fmt,val):struct.pack_into('<'+fmt,b,x,val)
def fix(b,magic):
    req(b[:4]==magic and len(b)%512==0,'signature')
    off,n=struct.unpack_from('<HH',b,4);req(n==len(b)//512+1 and 8<=off<=510-2*n,'USA bounds')
    q=bytearray(b);tag=q[off:off+2];req(tag not in (b'\0\0',b'\xff\xff'),'tag')
    for i in range(1,n):end=i*512-2;req(q[end:end+2]==tag,'USA mismatch');q[end:end+2]=q[off+2*i:off+2*i+2]
    return q
def protect(q,newtag):
    a=bytearray(q);off,n=struct.unpack_from('<HH',a,4);put(a,off,'H',newtag)
    for i in range(1,n):end=i*512-2;a[off+2*i:off+2*i+2]=q[end:end+2];put(a,end,'H',newtag)
    return bytes(a)
def record(lsn,prev,flags,body):
    return struct.pack('<QQQIIIIH6x',lsn,prev,0,len(body),0,1,24,flags)+body
def independent(active,inactive,home,delta):
    ta=fix(active,b'RCRD');old=fix(home[2048:3072],b'FILE');n=bytearray(old)
    for off in (88,96):put(n,off,'Q',get(old,off,'Q')+delta)
    req(n[88]==old[88] and n[96]==old[96],'observed byte range constraint')
    red=bytes(n[89:152]);undo=bytes(old[89:152])
    body=struct.pack('<12HqQ',7,7,40,63,104,63,24,1,56,33,4,2,9,85854)+red+b'\0'+undo+b'\0'
    termbody=struct.pack('<12HqQ',27,1,40,0,40,0,24,0,0,0,0,2,0,(1<<64)-1)
    start=get(ta,24,'H');epoch=get(ta,32,'Q')>>20
    # Compute LSN independently from absolute bytes and on-disk sequence width.
    lsn=(epoch<<20)+(26*P+start)//8
    u=record(lsn,0,0,body);end1=start+len(u);termlsn=(epoch<<20)+(26*P+end1)//8;z=record(termlsn,lsn,2,termbody);end2=end1+len(z)
    newtail=bytearray(ta);newtail[start:]=bytes(P-start);newtail[start:end1]=u;newtail[end1:end2]=z
    put(newtail,24,'H',end2);put(newtail,32,'Q',termlsn)
    tag=max(get(active,40,'H'),get(inactive,40,'H'))+1
    nt=protect(newtail,tag)
    nh=bytearray(home)
    put(n,8,'Q',lsn);nh[2048:3072]=protect(n,get(old,48,'H')+1)
    for i in (0,1):
        x=fix(home[i*1024:(i+1)*1024],b'FILE');nh[i*1024:(i+1)*1024]=protect(x,get(x,48,'H')+1)
    return nt,bytes(nh),lsn,termlsn,tag,body,termbody,end2

def cut(old,new,mask):return b''.join((new if mask&(1<<i) else old)[i*512:(i+1)*512] for i in range(8))
def valid_tail(raw):
    try:return o.d.LogRecordPage(raw,3,64)
    except (o.d.LogFileException,NotImplementedError,ValueError):return None
def check_fallback(actual,baseline_log):
    # Independent forensic tail selection on actual possibly torn state.
    # No mutation of fixture stream: parser only writes an in-memory copy.
    raw=bytearray(baseline_log.raw);raw[3*P:4*P]=actual
    parser=o.d.LogFileParser(io.BytesIO(raw));parser.prepare_for_writes();parser.apply_tail_page()
    req(parser.get_log_record_page_by_number(26).buf==baseline_log.page(2),'old active-tail fallback')
    parser.discard_changes()
def classify_counts(active,inactive,oldhome,nt,nh,base):
    tails=[cut(inactive,nt,i) for i in range(256)]
    decisions=[];stats=collections.Counter()
    for t in tails:
        v=valid_tail(t)
        if t==nt:
            req(v is not None,'complete fresh tail invalid');decisions.append('new')
        elif t==inactive:
            req(v is not None,'exact older tail invalid');decisions.append('old')
        else:
            req(v is None,'mixed fresh-tag tail USA accepted');decisions.append('torn')
        stats[decisions[-1]]+=1
    for t,decision in zip(tails,decisions):
        if decision!='new':check_fallback(t,base)
    stats['old_active_reader_fallback_verified']=255
    variants=[cut(oldhome,nh,i) for i in range(256)]
    counts=[0]*4
    for decision in decisions:
        for x in variants:
            if decision=='new':r=2 if x==nh else 1
            else:r=0 if x==oldhome else 3
            counts[r]+=1
    repeat=[0]*4
    for i in range(256):
        for j in range(256):repeat[2 if variants[i|j]==nh else 1]+=1
    bad=0
    for i in range(P):
        x=bytearray(nh);x[i]^=0x80;p=(i//512)*512
        if x[p:p+512] not in (oldhome[p:p+512],nh[p:p+512]):bad+=1
    return counts,repeat,bad,dict(stats)
def qualify(base,gen,lsn,term,body,termbody,end):
    req(gen.selected==base.selected and gen.roots==base.roots,'RSTR changed')
    req(gen.tail['page']==3 and gen.tail['end']==term and gen.tail['next']==end,'new selected tail extent')
    req(gen.page(2)==base.page(2),'active predecessor changed')
    roots=[]
    for rr in gen.roots:
        before=base.walk(rr);after=gen.walk(rr)
        req(len(after)==len(before)+2,'not one new two-record transaction')
        for (oh,ob),(nh,nb) in zip(before,after):
            req(ob==nb and {k:v for k,v in oh.items() if k!='pages'}=={k:v for k,v in nh.items() if k!='pages'},'historical rooted record changed')
        cp=gen.checkpoint(rr,after);oldcp=base.checkpoint(rr,before)
        req({k:v for k,v in cp.items() if k!='dependencies'}=={k:v for k,v in oldcp.items() if k!='dependencies'},'checkpoint state changed')
        for k in cp['dependencies']:
            a,b=cp['dependencies'][k],oldcp['dependencies'][k]
            req((a is None and b is None) or a['sha256']==b['sha256'],'checkpoint dependency changed')
        req(cp['oat_slot']=={'slot':24,'file_ref':1<<48,'type':128} and cp['transactions'] is None,'open target/txn dependency')
        req(cp['start']<lsn<term and after[-2][0]['lsn']==lsn and after[-1][0]['lsn']==term,'actual rooted append after analysis start')
        uh,ub=gen.lookup(lsn);th,tb=gen.lookup(term)
        req(ub==body and tb==termbody and uh['prev']==0 and uh['undo_next']==0 and th['prev']==lsn and th['undo_next']==0 and uh['tx']==th['tx']==24 and th['flags']==2,'independent native envelope/body')
        u=gen.action(lsn);t=gen.action(term)
        req((u['op'],u['undo_op'],u['slot'],u['vcn'],u['lcns'],u['rec'],u['attr_off'],u['block_off'],u['blocks'])==(7,7,24,9,[85854],56,33,4,2) and (t['op'],t['undo_op'])==(27,1),'native action')
        dp=[x for x in cp['dirty_entries'] if x['slot']==24 and x['vcn']<=9<x['vcn']+len(x['lcns'])]
        if dp:req(len(dp)==1 and dp[0]['lcns'][9-dp[0]['vcn']]==85854 and lsn>=dp[0]['oldest'],'existing DPT')
        roots.append(dict(root=rr['page'],before_records=len(before),after_records=len(after),dpt='retained' if dp else 'analysis creates entry',dirty_floor=dp[0]['oldest'] if dp else lsn))
    return roots
def main():
    q=argparse.ArgumentParser()
    q.add_argument('--producer',type=Path,required=True)
    q.add_argument('--dfir',type=Path,required=True)
    q.add_argument('--linux',type=Path,required=True)
    a=q.parse_args()
    code=o.R['pinned'](a.dfir,o.R['DFIR'],200000);o.d=types.ModuleType('dfir');exec(compile(code,'pinned DFIR parser','exec'),o.d.__dict__)
    o.L=o.R['pinned'](a.linux,'45676171f914fe06f4c1deabb2f190beddbcb88e188c9118310736afc2baee0b',2*1024*1024)
    o.FIXTURE=o.load_fixture();o.STATES=o.load_states(o.FIXTURE)
    base=o.Log(o.Volume(794));observed=o.Log(o.Volume(795))
    rawbase=o.STATES[794]
    active=base.raw[8192:12288];inactive=base.raw[12288:16384];oldhome=rawbase[368435200]
    # The observed native writer reused tail USA. Count distinct mixed raw
    # states that nevertheless pass the USA/page parser; do not infer atomicity.
    obs=observed.raw[12288:16384]
    mixed={cut(inactive,obs,i) for i in range(256)}-{inactive,obs}
    same_tag_stats={'distinct_mixed':len(mixed),'mixed USA/page_valid':sum(valid_tail(t) is not None for t in mixed),'old_tag':get(inactive,40,'H'),'observed_tag':get(obs,40,'H')}
    results=[]
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td);i=tmp/'in';i.mkdir()
        (i/'active-tail.bin').write_bytes(active);(i/'inactive-tail.bin').write_bytes(inactive);(i/'old-home.bin').write_bytes(oldhome)
        for n,delta in enumerate((1200000000,256*1234567,256*7654321)):
            target=tmp/f'out{n}';target.mkdir()
            r=subprocess.run([str(a.producer.resolve()),str(i),str(target),str(delta)],check=False,text=True,capture_output=True)
            req(r.returncode==0,r.stderr)
            rust=json.loads(r.stdout);nt=(target/'new-tail.bin').read_bytes();nh=(target/'new-home.bin').read_bytes()
            exp,eh,lsn,term,tag,body,tb,end=independent(active,inactive,oldhome,delta)
            req(nt==exp and nh==eh and (rust['update'],rust['terminal'],rust['newtail_usa'])==(lsn,term,tag),'Rust independent byte exact')
            if n==0:
                # The 120-second mutation's body should match native wire
                # reference exactly even though LSN/placement differs (one tx).
                req(body==observed.lookup(0x20357a)[1] and tb==observed.lookup(0x203595)[1],'actual observed body equality')
            state=rawbase.copy();log=bytearray(rawbase[363364352]);log[12288:16384]=nt;state[363364352]=bytes(log)
            o.STATES[900]=state;gen=o.Log(o.Volume(900))
            roots=qualify(base,gen,lsn,term,body,tb,end)
            newstate=state.copy();newstate[368435200]=nh;o.STATES[901]=newstate
            oldfile=o.Volume(794).file(38);newfile=o.Volume(901).file(38)
            req(get(newfile,8,'Q')==lsn and get(newfile,88,'Q')-get(oldfile,88,'Q')==delta and get(newfile,96,'Q')-get(oldfile,96,'Q')==delta,'generated home metadata')
            # Derive the target postimage from the independently parsed action,
            # not the Rust construction or higher-level expected delta.
            u=gen.action(lsn);off=u['rec']+u['attr_off']
            req(oldfile[off:off+len(u['undo'])]==u['undo'],'old preimage')
            x=bytearray(oldfile);x[off:off+len(u['redo'])]=u['redo'];put(x,8,'Q',lsn)
            req(protect(x,get(oldfile,48,'H')+1)==nh[2048:3072],'action-derived exact protected postimage')
            inv=bytearray(newfile);inv[off:off+len(u['undo'])]=u['undo'];put(inv,8,'Q',get(oldfile,8,'Q'));inv[48:54]=oldfile[48:54]
            req(inv==oldfile,'full normalized inverse')
            for neighbor in (0,1):
                a0=fix(oldhome[neighbor*1024:(neighbor+1)*1024],b'FILE');a1=fix(nh[neighbor*1024:(neighbor+1)*1024],b'FILE')
                a1[48:54]=a0[48:54];req(a0==a1,'unchanged logical neighbor')
            req(nh[3072:]==oldhome[3072:]==bytes(1024),'unaltered unallocated slot')
            req(o.Volume(794).data(38)==o.Volume(901).data(38),'unchanged data and extents')
            # Model only with trusted base full home arrays. Independent exact
            # cut enumeration; Rust tested all pair states and repeated redo.
            cnt,rep,bad,tailstat=classify_counts(active,inactive,oldhome,nt,nh,base)
            req(cnt==rust['cut_counts'] and rep==rust['repeat_counts'] and bad==rust['out_of_family_refused'],'independent cut oracle')
            # Negative dependency cases intentionally reject this bounded protocol;
            # never claim a second valid root can repair an unknown dependency.
            baddeps=[]
            for name,offset in [('root0_USA',510),('root1_USA',4096+510),('prior_tail_USA',8192+510)]:
                badstate=state.copy();z=bytearray(state[363364352]);z[offset]^=0x80;badstate[363364352]=bytes(z);o.STATES[902]=badstate
                try:o.Log(o.Volume(902))
                except Exception:baddeps.append(name)
                else:raise ValueError('bad dependency accepted')
            results.append(dict(delta=delta,update_lsn=lsn,forget_lsn=term,newtail_usa=tag,tail_sha256=h(nt),home_sha256=h(nh),roots=roots,cut_counts=cnt,repeat_counts=rep,tail_classes=tailstat,out_of_family_refused=bad,dependency_corruptions_refused=baddeps,exact_action_derived_postimage=True,normalized_inverse_exact=True,logical_neighbors_and_unallocated_slot_unchanged=True,data_and_extents_unchanged=True))
    print(json.dumps({'qualified':True,'scope':'standalone conditional native tail producer/read-only restart proof on exact #97 fixture; trusted old cohort and atomic 512B sector cuts; no bootstrap, retirement, foreign media or actual Windows recovery','cut_order':['OLD','REDO','ALREADY_NEW','REFUSE'],'observed_same_tag_boundary':same_tag_stats,'verified_variants':results},indent=2))
if __name__=='__main__':main()
