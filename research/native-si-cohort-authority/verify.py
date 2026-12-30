#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent exact-byte fixture/receipt oracle. No filesystem device I/O."""
import argparse,hashlib,json,struct,subprocess,tempfile,types
from pathlib import Path
H=Path(__file__).resolve().parent
P=4096;B=512
native=H.parent/'native-si-tail-producer'/'verify.py'
v=types.ModuleType('native98');v.__file__=str(native);exec(compile(native.read_bytes(),str(native),'exec'),v.__dict__)
o=v.o
sha=lambda b:hashlib.sha256(b).digest()
def req(x,m):
    if not x:raise ValueError(m)
def authority(boot,mft,hist,home,active,inactive,generation,slot,tail):
    # Independent wire encoder; exact raw bytes are authority, not a sidecar
    # containing the preimage. Checksum is over the first 480 bytes.
    a=bytearray(B)
    struct.pack_into('<8sIIQ8I4Q',a,0,b'RNTCA001',1,512,generation,slot,tail,4096,1024,512,36,38,1,9,85854,struct.unpack_from('<Q',active,32)[0],struct.unpack_from('<Q',home,2056)[0])
    a[88:106]=b''.join(home[i*1024+48:i*1024+54] for i in range(3))
    a[112:144]=sha(b'ROADNTFS-CA-VOL-v1\x00'+boot+mft)
    a[144:176]=sha(b'ROADNTFS-CA-HISTORY-v1\x00'+hist)
    a[176:208]=sha(active);a[208:240]=sha(inactive);a[240:272]=sha(home)
    a[480:]=sha(a[:480]);return bytes(a)
def c(old,new,mask):
    return b''.join((new if mask&(1<<i) else old)[i*B:(i+1)*B] for i in range(8))
def expected(old,new,tailold,tailnew):
    homes=[c(old,new,i) for i in range(256)]
    tails=[c(tailold,tailnew,i) for i in range(256)]
    # Ground truth uses exact fixture arrays rather than the implementation's
    # authority, normalization, digest or parsing path.
    def kind(t,h,k):
        if t==tailnew:return 2 if h==new and k else 1
        return 0 if h==old and not k else 3
    total=[0]*4;ordered=[0]*4;repeat=[0]*4
    for t in tails:
        for h in homes:
            for k in (0,1):total[kind(t,h,k)]+=1
    for t in tails:ordered[kind(t,old,0)]+=1
    phase2=[kind(tailnew,h,k) for h in homes for k in (0,1)]
    for index in phase2:ordered[index]+=1
    for i in range(512):
        for j in range(512):repeat[phase2[2*((i//2)|(j//2))+((i|j)&1)]]+=1
    # Successful receipt has exactly all six ack prerequisites, no error.
    # Raw NEW can exist despite a failed/faulted receipt; do not ACK then.
    ack=sum(1 for r in phase2 for m in range(128) if r==2 and m==63)
    return dict(counts=total,ordered=ordered,repeat=repeat,ackCount=ack,early=0)
def start(n,dir,*extra):
    r=subprocess.run(['node',str(H/'model.js'),n,str(dir),*extra],text=True,capture_output=True)
    req(r.returncode==0,r.stderr);return json.loads(r.stdout)
def restart_trials(root,common,active,old,nt,nh,ao,an,inactive):
    # Actual fresh process for every trial, with no supplied old/new image,
    # expected bytes, generator state, earlier input path or receipt.
    cases=[('before','OLD',inactive,old,bytes(B),ao),('tail_torn','OLD',c(inactive,nt,17),old,bytes(B),ao),
           ('tail_complete','REPAIR',nt,old,bytes(B),ao),('home_torn','REPAIR',nt,c(old,nh,85),bytes(B),ao),
           ('authority_first','REPAIR',nt,c(old,nh,2),an,ao),('home_first','REPAIR',nt,nh,bytes(B),ao),
           ('complete','NEW',nt,nh,an,ao),('second_interrupted_redo','REPAIR',nt,c(old,nh,85|2),an,ao),
           ('stale_missing_authority','REFUSE',nt,nh,an,bytes(B)),('order_violation','REFUSE',c(inactive,nt,17),c(old,nh,4),an,ao)]
    states={}
    for name,want,t,home,alternate,auth in cases:
        inp=root/name;inp.mkdir();out=inp/'out';out.mkdir()
        for key,payload in common.items():(inp/key).write_bytes(payload)
        for key,payload in {'active.bin':active,'candidate.bin':t,'home.bin':home,'old.auth':auth,'alternate.auth':alternate}.items():(inp/key).write_bytes(payload)
        st=start('recover',inp,str(out))['state'];req(st==want,'fresh restart '+name)
        if st=='REFUSE':req(not list(out.iterdir()),'refusal wrote output')
        elif st=='OLD':req((out/'home.bin').read_bytes()==old and not (out/'next.auth').exists(),'exact old without new auth')
        else:req((out/'home.bin').read_bytes()==nh and (out/'next.auth').read_bytes()==an,'exact new recover from disk only')
        states[name]=st
    return states
def main():
    q=argparse.ArgumentParser();q.add_argument('--dfir',type=Path,required=True);q.add_argument('--linux',type=Path,required=True);a=q.parse_args()
    code=o.R['pinned'](a.dfir,o.R['DFIR'],200000);o.d=types.ModuleType('dfir');exec(compile(code,'pinned parser','exec'),o.d.__dict__)
    o.L=o.R['pinned'](a.linux,'45676171f914fe06f4c1deabb2f190beddbcb88e188c9118310736afc2baee0b',2*1024*1024)
    o.FIXTURE=o.load_fixture();o.STATES=o.load_states(o.FIXTURE)
    base=o.Log(o.Volume(794));raw=o.STATES[794]
    active=base.raw[8192:12288];inactive=base.raw[12288:16384];old=raw[368435200]
    boot=raw[16777216];mft=raw[368398336];history=base.raw[:8192]+base.raw[16384:]
    common={'boot.bin':boot,'mft.bin':mft,'history.bin':history}
    prev=json.loads((H.parent/'native-si-tail-producer'/'results.json').read_bytes());all_results=[]
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        for n,s in enumerate(prev['verified_variants']):
            delta=s['delta'];nt,nh,lsn,term,tag,body,tb,end=v.independent(active,inactive,old,delta)
            req(sha(nt).hex()==s['tail_sha256'] and sha(nh).hex()==s['home_sha256'],'exact tested #98 arrays')
            # Native 63-byte action is blind to an otherwise valid differing
            # neighbor slack byte. Explicit constructive ambiguity witness.
            different=bytearray(old);different[700]^=1;v.fix(different[:1024],b'FILE')
            xt,xh,*_=v.independent(active,inactive,bytes(different),delta)
            req(xt==nt and xh!=nh and nh[:700]==xh[:700] and nh[701:]==xh[701:],'native terminal cannot bind unchanged neighbor slack')
            genstate=raw.copy();z=bytearray(raw[363364352]);z[12288:16384]=nt;genstate[363364352]=bytes(z);o.STATES[903]=genstate
            gen=o.Log(o.Volume(903));roots=v.qualify(base,gen,lsn,term,body,tb,end)
            newstate=genstate.copy();newstate[368435200]=nh;o.STATES[904]=newstate
            req(o.Volume(794).data(38)==o.Volume(904).data(38),'data/extents unchanged')
            aa=authority(boot,mft,history,old,active,inactive,1,0,2);an=authority(boot,mft,history,nh,nt,active,2,1,3)
            d=tmp/f'variant{n}';d.mkdir()
            for name,b in (common|{'active.bin':active,'inactive.bin':inactive,'old-home.bin':old,'new-tail.bin':nt,'new-home.bin':nh,'old-expected.auth':aa,'new-expected.auth':an}).items():(d/name).write_bytes(b)
            r=start('test',d);want=expected(old,nh,inactive,nt)
            req(all(r[k]==val for k,val in want.items()),'independent exact cut/receipt counts')
            req(r['oldAuthority']==sha(aa).hex() and r['newAuthority']==sha(an).hex(),'independent wire digest')
            req(r['negatives']=={'home':4096,'old_authority':512,'alternate':512} and r['successorAnchor'],'negative gates/successor anchor')
            trials=restart_trials(d,common,active,old,nt,nh,aa,an,inactive)
            all_results.append(dict(delta=delta,roots=roots,**r,freshProcessRestarts=trials,native_action_alone_cannot_bind_neighbor=True))
    print(json.dumps({'qualified':True,'scope':'conditional compact authority on bound #97/#98 SI profile; independent exact masks, no actual mounted FS or native replay','labels':['OLD','REPAIR','NEW','REFUSE'],'authority_sector_bytes':512,'authority_slots_bytes':1024,'preexisting_old_authority_required':True,'steady_state_one_transition_persistence_phases':2,'bootstrap_extra_authority_phase':1,'results':all_results},indent=2))
if __name__=='__main__':main()
