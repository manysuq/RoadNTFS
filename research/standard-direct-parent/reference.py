#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Generate ordinary registered fixtures, independently compare pure candidates.
No real-device/image parameter, mount, recovery, or post-generation image mutation."""
import argparse,hashlib,json,os,re,stat,struct,subprocess,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'registered-sf'))
import stock_matrix as sm
nt=sm.nt;B=4096;R=1024
I30='$I30'.encode('utf-16le')
MASK=(1<<48)-1
TIMES=((135000000000000001,135000000000000002),(135000000000000003,135000000000000004))
def g(b,p,t):return struct.unpack_from('<'+t,b,p)[0]
def p(b,o,t,v):struct.pack_into('<'+t,b,o,v)
def sha(b):return hashlib.sha256(b).hexdigest()
def decode(raw):
    assert len(raw) in (R,B) and raw[:4] in (b'FILE',b'INDX')
    off,n=struct.unpack_from('<HH',raw,4)
    assert n==len(raw)//512+1
    tag=g(raw,off,'H');assert 0<tag<65535
    x=bytearray(raw)
    for i in range(1,n):
        end=i*512-2;assert g(raw,end,'H')==tag
        x[end:end+2]=raw[off+2*i:off+2*i+2]
    return x
def seal(x):
    x=bytearray(x);off,n=struct.unpack_from('<HH',x,4);tag=g(x,off,'H')
    next_tag=1 if tag==65534 else tag+1
    p(x,off,'H',next_tag)
    for i in range(1,n):
        end=i*512-2;x[off+2*i:off+2*i+2]=x[end:end+2];p(x,end,'H',next_tag)
    return bytes(x)
def name_of(r,o):
    n=r[o+9];off=g(r,o+10,'H')
    return bytes(r[o+off:o+off+2*n]) if n else b''
def attr(r,kind,name=b'',required=True):
    a=[(o,l) for k,o,l in nt.attrs(r) if k==kind and name_of(r,o)==name]
    if not required and not a:return None
    assert len(a)==1,(kind,name,len(a))
    return a[0]
def resident(r,kind,name=b'',required=True):
    x=attr(r,kind,name,required)
    if x is None:return None
    o,l=x;assert r[o+8]==0 and g(r,o+12,'H')==0
    size=g(r,o+16,'I');at=g(r,o+20,'H')
    assert at+size<=l
    return o+at,size
def mapping(r,kind,name=b''):
    o,l=attr(r,kind,name);a=r[o:o+l];assert a[8]==1 and g(a,16,'Q')==0
    i=g(a,32,'H');vcn=0;lcn=0;out=[]
    while a[i]:
        h=a[i];i+=1;ll=h&15;ol=h>>4;assert ll and ol and i+ll+ol<=len(a)
        n=int.from_bytes(a[i:i+ll],'little');i+=ll
        lcn+=int.from_bytes(a[i:i+ol],'little',signed=True);i+=ol
        assert n>0 and lcn>0;out.append((vcn,lcn,n));vcn+=n
    alloc,size,init=struct.unpack_from('<QQQ',a,40)
    assert vcn*B==alloc and 0<size<=init<=alloc and size==init
    return out,alloc,size
def stream(seed,r,kind,name=b''):
    m,alloc,size=mapping(r,kind,name)
    return b''.join(seed[l*B:(l+n)*B] for _,l,n in m)[:size],m,alloc
def clusters(runs):return {j for _,l,n in runs for j in range(l,l+n)}
def refkey(key):
    n=key[64];assert n and len(key)==66+2*n and key[65]<=3
    return (g(key,0,'Q'),key[65],struct.unpack_from('<'+'H'*n,key,66))
def tree(root,pages,table,target_ref,identity,parent_ref):
    seen=set();order=[];matches=[];levels=[]
    def visit(raw,h,num,depth):
        levels.append(depth);off,used,total,flags=struct.unpack_from('<IIII',raw,h)
        assert h+total==len(raw) and flags in (0,1)
        pos=h+off;end=h+used
        while pos+16<=end:
            ref,size,kl,fl,res=struct.unpack_from('<QHHHH',raw,pos)
            assert size>=16 and pos+size<=end and res==0 and fl<=3 and bool(fl&1)==bool(flags)
            assert size==(16+kl+(8 if fl&1 else 0)+7)&~7
            if fl&1:
                child=g(raw,pos+size-8,'Q')
                assert child<len(pages) and child not in seen;seen.add(child)
                n=decode(pages[child]);assert g(n,16,'Q')==child
                visit(n,24,child,depth+1)
            if fl&2:
                assert kl==0 and pos+size==end;return
            key=bytes(raw[pos+16:pos+16+kl]);ident=refkey(key);assert ident[0]==parent_ref
            folded=tuple(table[x] for x in ident[2]);order.append(folded)
            if ref&MASK==target_ref&MASK or folded==tuple(table[x] for x in identity[2]):
                assert ref==target_ref and ident==identity
                matches.append((num,pos+24,key[8:64]))
            pos+=size
        raise AssertionError("missing terminal")
    visit(root,16,-1,1)
    assert len(seen)==len(pages) and all(a<b for a,b in zip(order,order[1:]))
    assert len(matches)==1
    return matches[0],len(order),max(levels)
def one(target,parent,pages,file,table,ticks):
    at=(file%4)*R;tr=decode(target[at:at+R]);si,slen=resident(tr,0x10);fn,flen=resident(tr,0x30)
    assert slen in (48,72);key=bytes(tr[fn:fn+flen]);identity=refkey(key);parent_id=identity[0]&MASK
    target_ref=file|(g(tr,16,'H')<<48)
    pat=(parent_id%4)*R;pr=decode(parent[pat:pat+R]);root,len_root=resident(pr,0x90,I30)
    (node,dup,orig_i30),keys,depth=tree(pr[root:root+len_root],pages,table,target_ref,identity,identity[0])
    p(tr,si+8,'Q',ticks[0]);p(tr,si+16,'Q',ticks[1])
    _,allocated,data_size=mapping(tr,0x80)
    complete=bytes(tr[si:si+32])+struct.pack('<QQII',allocated,data_size,g(tr,si+32,'I'),0)
    assert len(complete)==56
    old_fn=bytes(tr[fn+8:fn+64]);tr[fn+8:fn+64]=complete
    new_target=bytearray(target);new_target[at:at+R]=seal(tr)
    new_parent=bytearray(parent);new_pages=list(pages)
    if node==-1:
        pr[root+dup:root+dup+56]=complete;new_parent[pat:pat+R]=seal(pr)
    else:
        idx=decode(pages[node]);idx[dup:dup+56]=complete;new_pages[node]=seal(idx)
    # Independent semantic reread of the resulting candidate.
    t2=decode(new_target[at:at+R]);assert bytes(t2[fn+8:fn+64])==complete
    pr2=decode(new_parent[pat:pat+R]);loc,k2,d2=tree(pr2[root:root+len_root],new_pages,table,target_ref,identity,identity[0])
    assert (loc[0],loc[1],loc[2],k2,d2)==(node,dup,complete,keys,depth)
    return (bytes(new_target),bytes(new_parent),new_pages), dict(node=node,dup_offset=dup,keys=keys,depth=depth,
        seed_fn_data_size=g(old_fn,40,'Q'),seed_index_data_size=g(orig_i30,40,'Q'),actual_data_size=data_size,
        crosses_trailer=(node>=0 and any(dup<=o<dup+56 for o in range(510,B,512))))
def wrapped_inputs(seed,ids):
    sec=g(seed,11,'H');cl=sec*seed[13];raw_rs=g(seed,64,'b')
    assert (sec,cl,2**(-raw_rs)if raw_rs<0 else cl*raw_rs)==(512,B,R)
    first=g(seed,48,'Q')*B;mf=decode(seed[first:first+R]);runs,_,size=mapping(mf,0x80)
    def rec(n):
        pos=nt.mapstart(runs,n*R,R,B);r=decode(seed[pos:pos+R]);assert g(r,44,'I')==n;return r
    def group(n):
        pos=nt.mapstart(runs,(n//4)*B,B,B);return seed[pos:pos+B],pos
    file=ids[0];target,tpos=group(file);tr=rec(file);fn,flen=resident(tr,0x30);ident=refkey(tr[fn:fn+flen])
    parent_id=ident[0]&MASK;parent,ppos=group(parent_id);pr=rec(parent_id)
    assert parent_id==5 and g(pr,16,'H')==ident[0]>>48
    _,root_len=resident(pr,0x90,I30)
    index_bytes,ir,ia=stream(seed,pr,0xa0,I30)
    assert len(index_bytes)==ia and ia%B==0
    index_pages=[index_bytes[x:x+B]for x in range(0,len(index_bytes),B)]
    lcns=[l+j for _,l,n in ir for j in range(n)]
    bm,blen=resident(pr,0xb0,I30);bits=pr[bm:bm+blen]
    assert all(((bits[i//8]>>(i%8))&1)==(i<len(lcns)) for i in range(8*len(bits)))
    up,ur,_=stream(seed,rec(10),0x80);assert len(up)==131072
    table=struct.unpack('<65536H',up)
    assert all(table[table[i]]==table[i] for i in range(65536))
    # Selected named native ownership/allocation geometry proof, not an
    # exhaustive all-owner kernel census and not a lease for future writes.
    groups=[clusters(runs),clusters(ir),clusters(ur)]
    for n in [1,2,*ids]:
        groups.append(clusters(mapping(rec(n),0x80)[0]))
    assert all(not a&b for i,a in enumerate(groups)for b in groups[:i])
    bm,br,_=stream(seed,rec(6),0x80)
    assert all((bm[c//8]>>(c%8))&1 for group in groups for c in group)
    volclusters=len(seed)//B
    wire=struct.pack('<6Q',file,g(tr,16,'H'),parent_id,g(pr,16,'H'),volclusters,len(lcns))
    wire+=target+parent+up+b''.join(struct.pack('<Q',l)+page for l,page in zip(lcns,index_pages))
    return wire,(target,parent,index_pages),table,lcns,dict(
        file=file,parent=parent_id,root_value_len=root_len,target_group_lcn=tpos//B,parent_group_lcn=ppos//B,
        index_runs=ir,index_blocks=len(lcns),upcase_sha256=sha(up))
def observe(fixture,trace,expected_v,expected_r,density):
    image=fixture['image'];assert stat.S_ISREG(image.stat().st_mode) and not image.is_symlink()
    seed=image.read_bytes();assert len(seed)==128<<20
    assert nt.cli('ntfscat',str(image),'/stream.bin')==expected_v
    assert nt.cli('ntfscat',str(image),'/lab-reserved.bin')==expected_r
    log=nt.cli('ntfscat',str(image),'/$LogFile');assert log and set(log)=={255}
    wire,state,table,lcns,out=wrapped_inputs(seed,fixture['ids'])
    result=subprocess.run([str(trace)],input=wire,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
    expected=[];stats=[];sizes=[]
    for ticks in TIMES:
        state,row=one(*state,fixture['ids'][0],table,ticks)
        expected.append(state[0]+state[1]+b''.join(state[2]))
        stats.append(row);sizes.append(len(expected[-1]))
    assert result.stdout==b''.join(expected)
    first=stats[0];vcn=first['node'];lcn=lcns[vcn] if vcn>=0 else None
    line=result.stderr.decode().strip()
    assert line==f"external,{vcn},{lcn},{first['dup_offset']} keys={first['keys']} pages={len(lcns)} depth={first['depth']} re_admissions=2"
    assert image.read_bytes()==seed
    out.update(case=density,seed_sha256=sha(seed),location=first,second=stats[1],lcn=lcn,
      compared_bytes=sum(sizes),tree_keys=first['keys'],depth=first['depth'],two_re_admissions=True,
      native_data_readback=True,native_log_unchanged=True,whole_seed_unchanged=True)
    return out
def main():
    q=argparse.ArgumentParser(description=__doc__);q.add_argument('--trace',type=Path,required=True)
    args=q.parse_args();trace=args.trace.resolve();assert trace.is_file()and not trace.is_symlink() and os.geteuid()!=0
    v,r=sm.rg.payload();data=v[0];reserve=r[:2048*B]
    with tempfile.TemporaryDirectory(prefix='rntfs-direct-parent-native-')as tmp:
        base=Path(tmp)
        for density,num in [('sparse',0),('dense',1024)]:
            pth=base/density;pth.mkdir()
            fixture=sm.gate.prep(pth,True,[data]*3,reserve,0,bystanders=num)
            print('PARENT_NATIVE '+json.dumps(observe(fixture,trace,data,reserve,density)),flush=True)
if __name__=='__main__':main()
