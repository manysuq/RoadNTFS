#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Literal independent native ownership, DATA, SI and shared D/WAL model."""
import struct
import layout as gate
from geometry_positive import marker
from origin_fixture import flatten,compact
fw=gate.fw;rg=fw.rg;nt=fw.nt;B=4096
def records(f,seed):
    mft=nt.get(seed,48,'Q')*B;ml=nt.data(nt.rec_decode(seed[mft:mft+1024],512))[3]
    pos=[nt.mapstart(ml,i*1024,1024,B)for i in f['ids'][:2]]
    return pos,[seed[p:p+1024]for p in pos]
def choose(T,Q,lcn,base,logical,start,count,policy,cap=4):
    n,k=len(T),len(Q);tail=logical[0]%B;A=list(T);R=list(Q)
    if policy==2 and count<=cap:return True,'small',A,R
    for j in range(count):
        v=start+j;slot=k-1 if tail and v==n-1 else j
        A[v],R[slot]=R[slot],A[v]
    reason=None
    try:marker(A,R)
    except AssertionError:reason='relative-capacity'
    if reason is None:
        runs=[compact([lcn[c]for c in t])for t in (A,R)]
        if any(len(z)>32 for z in runs):reason='native-capacity'
        else:
            try:
                for i,rs in enumerate(runs):rg.pairs.new_record(base[i],rs,(n,k)[i],logical_bytes=logical[i])
            except rg.pairs.DoesNotFit:reason='native-capacity'
    if reason is not None:
        assert policy and count<=cap,(reason,count)
        return True,reason,list(T),list(Q)
    return False,'S',A,R
def relative_runs(T,Q):
    n=len(T);runs=[]
    for arr in (T,Q):
        rows=[]
        for p in arr:
            if rows and rows[-1][0]+rows[-1][1]==p and (rows[-1][0]<n)==(p<n):rows[-1][1]+=1
            else:rows.append([p,1])
        runs.append(rows)
    return runs

def marker_layout(T,Q,mode):
    if not mode:return marker(T,Q)
    n,k=len(T),len(Q)
    if T==list(range(n)) and Q==list(range(n,n+k)):return bytes(512)
    a,b=relative_runs(T,Q);assert max(len(a),len(b))<=96 and len(a)+len(b)<=121
    w=bytearray(512);struct.pack_into('<4sHHBBH',w,0,b'RWM2',n,k,len(a),len(b),0)
    for i,(p,l) in enumerate(a+b):struct.pack_into('<HH',w,12+i*4,p,l)
    return bytes(w)

def encoded_bytes(runs):
    last=0;z=1
    for _,l,k in runs:
        z+=1+len(nt.minimal(k,True))+len(nt.minimal(l-last,True));last=l
    return z

def choose_extended(T,Q,lcn,base,logical,start,count,policy,cap,mode):
    # Independent literal pagewise model. Each candidate swaps exactly
    # its actual predecessor list slice, then independent native writer
    # checks BOTH resulting FILE records against their exact base records.
    if not mode:
        fixed,why,A,R=choose(T,Q,lcn,base,logical,start,count,policy,cap)
        return fixed,why,A,R,0
    if policy==2 and count<=cap:return True,'small',list(T),list(Q),0
    n,k=len(T),len(Q);tail=bool(logical[0]%B);usable=k-tail
    terminal=tail and start+count==n;full=count-terminal
    assert 0<count<=usable and 0<=start<=n-count
    reserve_lcn={lcn[c]:v for v,c in enumerate(Q)}
    choices={0}
    if mode==2 and full:
        choices.add(usable-full)
        if start in Q:choices.add(Q.index(start))
        if start and lcn[T[start-1]]+1 in reserve_lcn:choices.add(reserve_lcn[lcn[T[start-1]]+1])
        right=lcn[T[start+count]] if start+count<n else lcn[Q[-1]] if terminal else None
        if right is not None and right-full in reserve_lcn:choices.add(reserve_lcn[right-full])
        if lcn[T[start]]-1 in reserve_lcn:choices.add(reserve_lcn[lcn[T[start]]-1]+1)
        if lcn[T[start+full-1]]+1 in reserve_lcn:choices.add(reserve_lcn[lcn[T[start+full-1]]+1]-full)
    best=None;relative=False
    for q in sorted(choices):
        if not 0<=q<=usable-full or (full==0 and q):continue
        A,R=list(T),list(Q)
        A[start:start+full],R[q:q+full]=R[q:q+full],A[start:start+full]
        if terminal:A[-1],R[-1]=R[-1],A[-1]
        assert len(set(A+R))==n+k and set(A+R)==set(range(n+k))
        assert A[:start]==T[:start] and A[start+count:]==T[start+count:]
        if tail:assert {A[-1],R[-1]}=={n-1,n+k-1}
        try:marker_layout(A,R,mode)
        except AssertionError:continue
        relative=True
        runs=[compact([lcn[c]for c in t])for t in (A,R)]
        if max(map(len,runs))>96:continue
        try:
            for i,rs in enumerate(runs):rg.pairs.new_record(base[i],rs,(n,k)[i],logical_bytes=logical[i])
        except rg.pairs.DoesNotFit:continue
        nr=list(map(len,runs));rrel=sum(map(len,relative_runs(A,R)))
        score=(sum(nr),max(nr),nr[0],sum(map(encoded_bytes,runs)),rrel,q)
        if best is None or score<best[0]:best=(score,A,R,q)
    if best is not None:return False,'S',best[1],best[2],best[3]
    reason='native-capacity' if relative else 'relative-capacity'
    assert policy and count<=cap,(reason,count)
    return True,reason,list(T),list(Q),0

def pressure(f,seed,logical):
    n,k=((a+B-1)//B for a in logical);lcn=flatten(f['origins'][0])+flatten(f['origins'][1])
    T=list(range(n));Q=list(range(n,n+k));_,base=records(f,seed)
    jobs=[];last=None;saw=False
    def add(v):
        nonlocal T,Q,last,saw
        fixed,why,T,Q=choose(T,Q,lcn,base,logical,v,4,1)
        jobs.append([(v*B+7,4*B-14)])
        if fixed:saw=True
        else:last=v
        return fixed
    for j in range(24):add(32+j*13)
    assert saw and last is not None
    assert not add(last)
    for j in range(8):add(620+j*13)
    assert last is not None
    assert not add(last)
    return jobs
def payload(call,count,entropy=False):
    if not entropy:
        return bytes((call*57+(i//B)*29+(i%B)*5)&255 for i in range(count))
    # Independent integer SplitMix64, not the kernel dictionary.
    mask=(1<<64)-1;step=0x9e3779b97f4a7c15
    state=0xd6e8feb86659fd93^((call*step)&mask)
    out=bytearray()
    for _ in range((count+7)//8):
        state=(state+step)&mask
        x=state;x=((x^(x>>30))*0xbf58476d1ce4e5b9)&mask
        x=((x^(x>>27))*0x94d049bb133111eb)&mask;x^=x>>31
        out.extend(struct.pack('<Q',x))
    return bytes(out[:count])
def pack_exact(raw):
    # Literal independent first-use dictionary. No hash-table or kernel
    # FFI shared with the Rust implementation.
    assert len(raw) in (2*B,4*B,6*B,8*B)
    chunks=[raw[i:i+256]for i in range(0,len(raw),256)]
    dictionary=[];index={}
    indices=[]
    for z in chunks:
        if z not in index:index[z]=len(dictionary);dictionary.append(z)
        indices.append(index[z])
    used=16+len(indices)+256*len(dictionary)
    if (used+B-1)//B>=len(raw)//B:return None
    data=struct.pack('<4sIHHI',b'FPC1',used,len(indices),len(dictionary),0)+bytes(indices)+b''.join(dictionary)
    assert len(data)==used and b''.join(dictionary[i]for i in indices)==raw
    return used,data+bytes((-used)%B)
def model(f,seed,logical,jobs,stamps,policy,cap,separate,*,one_mount=False,fixed_pipeline=False,fixed_worker=False,fixed_pack=False,fixed_late=False,entropy=False,packed_witness=None,s_layout=0,slot_witness=None,native_run_witness=None,witness_certificate=None):
    a,b=logical;n,k=((x+B-1)//B for x in logical);tail=a%B;assert tail==b%B
    lcn=flatten(f['origins'][0])+flatten(f['origins'][1]);T=list(range(n));Q=list(range(n,n+k))
    pos,base=records(f,seed);rec=list(base);truth=bytearray(seed)
    ctl=f['ranges'][2];mask=bytes(512);tag=0;epoch=0;cs=ce=ct=0;cm=bytes(512);hs=0
    rank=call=lay=cl=0;routes=[];checkpoints=[];homes=[];layouts=[];pending_fixed=False
    assert not fixed_pipeline or separate
    assert not(fixed_worker or fixed_pack or fixed_late)or fixed_pipeline
    codec=gate if separate else gate.multi
    def wire(cookie,kind,*args,**kw):
        if separate:
            kw.update(layout=lay,**({"prior_layout":prior_layout,"base_layout":cl}if kind==0 else {}))
        return codec.wire(cookie,kind,*args,**kw)
    def physical(c):return lcn[c]*B
    def block(c):p=physical(c);return bytes(truth[p:p+B])
    def replicas(at,z):truth[ctl+at*B:ctl+(at+2)*B]=z*2
    def materialize_file():
        before=[bytes(truth[p:p+B])for p in f['plans']]
        for p,r in zip(pos,rec):truth[p:p+1024]=r
        changed=sum(old!=truth[p:p+B]for p,old in zip(f['plans'],before))
        homes.append((changed,len(f['plans'])-changed)if separate else (len(f['plans']),0))
    def checkpoint():
        nonlocal cs,ce,ct,cm,cl,pending_fixed
        if ce==epoch:return
        cs+=1;ce=epoch;ct=tag;cm=mask;cl=lay
        if not pending_fixed:materialize_file()
        pending_fixed=False
        replicas(8+2*(cs%2),wire(f['cookie'],2,cs,ce,ct,after=cm));checkpoints.append(ce)
    split=len(jobs) if one_mount else len(jobs)//2
    for g,group in enumerate(jobs):
        if g in (0,split):
            hs+=1;replicas(2*(hs%2),wire(f['cookie'],1,hs,epoch,tag,after=mask))
        dirty={};who={}
        for off,count in group:
            assert 0<=off<a and off+count<=a
            call+=1;data=payload(call,count,entropy)
            if off%B==0 and count%B==0:
                for j in range(count//B):
                    v=off//B+j
                    dirty[v]=bytearray(data[j*B:(j+1)*B])
                    who[v]=call
            else:
                for i in range(count):
                    v,j=divmod(off+i,B)
                    if v not in dirty:dirty[v]=bytearray(block(T[v]))
                    dirty[v][j]=data[i];who[v]=call
        windows=[]
        for v in sorted(dirty):
            if windows and v==windows[-1][-1]+1 and len(windows[-1])<k-bool(tail):windows[-1].append(v)
            else:windows.append([v])
        for win in windows:
            if epoch-ce>=32:checkpoint()
            fixed,why,A,R,slot=choose_extended(T,Q,lcn,base,logical,win[0],len(win),policy,cap,s_layout)
            if not fixed and slot_witness is not None:slot_witness.append((epoch+1,slot))
            if fixed:
                # A native-capacity fallback first attempted S and drains
                # a preceding fixed run before that native builder.
                if not fixed_pipeline or not pending_fixed or (why=='native-capacity'and not fixed_late):checkpoint()
            elif pending_fixed:checkpoint()
            old=[];new=[];delta=[]; old_dest=[]
            for j,v in enumerate(win):
                p=physical(A[v]);m=tail if tail and v==n-1 else B
                if witness_certificate is not None:old_dest.append(bytes(truth[p:p+B]))
                if fixed:old.append(bytes(truth[p:p+B]))
                truth[p:p+m]=dirty[v][:m];z=bytes(truth[p:p+B]);delta.append(z)
                if fixed:new.append(z)
            prior=mask;T,Q=A,R;prior_layout=lay
            if not fixed:lay+=1
            rank=max(rank,max(who[v]for v in win));stamp=stamps[rank]
            m=bytearray(marker_layout(T,Q,s_layout));struct.pack_into('<QQ',m,496,rank,stamp);mask=bytes(m)
            runs=[compact([lcn[c]for c in t])for t in (T,Q)]
            if native_run_witness is not None:native_run_witness.append(tuple(map(len,runs)))
            rec[0]=rg.pairs.new_record(rec[0],runs[0],n,logical_bytes=logical[0])
            if not separate or not fixed:
                rec[1]=rg.pairs.new_record(rec[1],runs[1],k,logical_bytes=logical[1])
            z=nt.rec_decode(rec[0],512);p,=[x for kind,x,l in nt.attrs(z)if kind==16];si=p+nt.get(z,p+20,'H')
            r=bytearray(rec[0]);struct.pack_into('<QQ',r,si+8,stamp,stamp);rec[0]=bytes(r)
            whole=rg.typed.crc(b''.join(struct.pack('<I',rg.typed.crc(block(c)))for c in T))
            epoch+=1
            fixed_data=(win[0],b"".join(old),b"".join(new))if fixed else None
            packed=None
            if fixed:
                assert 1<=len(old)==len(new)==len(win)<=cap
                bank=ctl+(22+8*(epoch%2))*B
                rawbody=b"".join(old+new)
                packed=pack_exact(rawbody)if fixed_pack else None
                body=packed[1]if packed else rawbody
                truth[bank:bank+len(body)]=body
                if packed_witness is not None:packed_witness.append((epoch,2*len(win),len(body)//B,packed[0]if packed else 0))
            z=wire(f['cookie'],0,hs,epoch,rg.typed.crc(b''.join(delta)),prior,mask,
                         base_epoch=ce,base_serial=cs,base_tag=ct,whole=whole,prev=tag,base_mask=cm,fixed=fixed_data)
            if fixed and fixed_pipeline:
                z=bytearray(z);assert struct.unpack_from('<I',z,1116)[0]==1
                struct.pack_into('<I',z,1116,3 if packed else 2)
                if packed:struct.pack_into('<II',z,1672,packed[0],rg.typed.crc(packed[1]))
                struct.pack_into('<I',z,B-4,rg.typed.crc(z[:-4]))
                z=bytes(z)
            if witness_certificate is not None:
                assert not fixed and len(win)==4
                z=witness_certificate(z,win[0],old_dest,delta)
                bank=(4,6,12)[epoch%3]
            else:bank=4+2*(epoch%2)
            tag=struct.unpack_from('<I',z,B-4)[0];replicas(bank,z)
            layouts.append(lay);routes.append((epoch,'F'if fixed else 'S',win[0],len(win),why))
            if fixed:
                if fixed_pipeline:
                    materialize_file()
                    pending_fixed=True
                    if fixed_worker:checkpoint()
                else:checkpoint()
        if g in (split-1,len(jobs)-1):
            checkpoint();hs+=1;replicas(2*(hs%2),wire(f['cookie'],1,hs,epoch,tag,after=mask))
    assert epoch==ce and call==len(stamps)
    if tail:
        assert {T[-1],Q[-1]}=={n-1,n+k-1}
        for c in (n-1,n+k-1):
            p=physical(c)+tail;assert truth[p:p+B-tail]==seed[p:p+B-tail]
    visible=[b''.join(block(c)for c in t)[:l]for t,l in zip((T,Q),logical)]
    return truth,visible,routes,checkpoints,homes,layouts
