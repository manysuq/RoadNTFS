#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent full native census/pin oracle on generated regular fixtures.
No mount, replay, raw device, or post-generation image mutation."""
import argparse,hashlib,importlib.util,json,os,struct,subprocess,tempfile
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'standard-direct-parent'/'reference.py'
spec=importlib.util.spec_from_file_location('parent_ref',P);pr=importlib.util.module_from_spec(spec);spec.loader.exec_module(pr)
sm,nt,B,R=pr.sm,pr.nt,pr.B,pr.R
I30=pr.I30
DOMAIN=b"ROADNTFS-DIRECT-NATIVE-PIN-V1\0"
TIMES=pr.TIMES
def u(b,o,f):return struct.unpack_from('<'+f,b,o)[0]
def p(b,o,f,v):struct.pack_into('<'+f,b,o,v)
def q(v):return struct.pack('<Q',v)
def bit(a,n):return (a[n//8]>>(n%8))&1
def field(tag,v):return q(tag)+q(len(v))+v
def sha(x):return hashlib.sha256(x).hexdigest()
def mapping_all(a,volume):
    assert a[8]==1 and u(a,16,'Q')==0
    pos=u(a,32,'H');off=0;physical=0
    while a[pos]:
        header=a[pos];pos+=1;ll=header&15;ol=header>>4
        assert ll and pos+ll+ol<=len(a)
        n=int.from_bytes(a[pos:pos+ll],'little');pos+=ll;assert n
        if ol:
            physical+=int.from_bytes(a[pos:pos+ol],'little',signed=True);pos+=ol
            assert 0<=physical and physical+n<=volume
            yield off,physical,n
        else:yield off,None,n
        off+=n
    if off:assert off==u(a,24,'Q')+1
def intervals(mft,roles,volume):
    result=[]
    for owner,kind,name in roles:
        raw=mft[owner*R:(owner+1)*R];r=pr.decode(raw);seq=u(r,16,'H')
        o,n=pr.attr(r,kind,name)
        for v,l,c in mapping_all(r[o:o+n],volume):
            assert l is not None
            result.append((owner,seq,kind,int(name==I30),v,l,c))
    return result
def exhaustive(mft,mft_bitmap,vol_bitmap,protected,volume):
    n=len(mft)//R;assert not any(bit(mft_bitmap,i)for i in range(n,len(mft_bitmap)*8))
    allocated=streams=physical=sparse=0;found=set();other_named=set()
    for i in range(n):
        raw=mft[i*R:(i+1)*R]
        if not any(raw):assert not bit(mft_bitmap,i);continue
        r=pr.decode(raw);active=bool(u(r,22,'H')&1)
        assert active==bool(bit(mft_bitmap,i))
        if not active:continue
        assert u(r,44,'I')==i and u(r,32,'Q')==0
        allocated+=1;seq=u(r,16,'H');assert seq
        for kind,o,l in nt.attrs(r):
            assert kind!=0x20
            if r[o+8]==0:continue
            streams+=1;name=pr.name_of(r,o);a=r[o:o+l]
            if name and (i,kind,name)!=(5,0xa0,I30):other_named.add(name.decode('utf-16le'))
            for v,phys,c in mapping_all(a,volume):
                if phys is None:sparse+=1;continue
                physical+=1
                for j,span in enumerate(protected):
                    owner,seq2,kind2,named,v2,lcn,clusters=span
                    if phys<lcn+clusters and lcn<phys+c:
                        assert j not in found and (i,seq,kind,v,phys,c)==(owner,seq2,kind2,v2,lcn,clusters)
                        assert name==(I30 if named else b'') and u(a,12,'H')==0
                        found.add(j)
    assert len(found)==len(protected)
    for i,a in enumerate(protected):
        l,c=a[-2:]
        assert all(bit(vol_bitmap,j)for j in range(l,l+c))
        for b in protected[:i]:assert l>=b[-2]+b[-1] or b[-2]>=l+c
    return (n,allocated,streams,physical,sparse,len(protected),sum(r[-1]for r in protected),physical*len(protected)),sorted(other_named)
def guard(current,dirty):
    r=pr.decode(current[3*R:4*R]);pos,size=pr.resident(r,0x70)
    assert size==12 and r[pos+8:pos+10]==b'\x03\x01' and u(r,pos+10,'H')==int(not dirty)
    p(r,pos+10,'H',int(dirty));out=bytearray(current);out[3*R:4*R]=pr.seal(r);return bytes(out)
def observe(fixture,trace,expected_v,expected_r,density):
    image=fixture['image'];assert image.is_file()and not image.is_symlink()
    seed=image.read_bytes();assert len(seed)==128<<20
    assert nt.cli('ntfscat',str(image),'/stream.bin')==expected_v
    assert nt.cli('ntfscat',str(image),'/lab-reserved.bin')==expected_r
    boot=seed[:512];mfirst=u(boot,48,'Q')*B;volume=len(seed)//B
    mft,runs,_=pr.stream(seed,pr.decode(seed[mfirst:mfirst+R]),0x80)
    def rec(n):return pr.decode(mft[n*R:(n+1)*R])
    parent=5;file,reserve,control=fixture['ids']
    mb,_,_=pr.stream(seed,rec(0),0xb0)
    vb,_,_=pr.stream(seed,rec(6),0x80)
    mirror,_,_=pr.stream(seed,rec(1),0x80)
    log,_,_=pr.stream(seed,rec(2),0x80)
    ctl,_,_=pr.stream(seed,rec(control),0x80)
    up,_,_=pr.stream(seed,rec(10),0x80)
    assert mirror==mft[:B] and log==nt.cli('ntfscat',str(image),'/$LogFile') and set(log)=={255}
    assert vb==nt.cli('ntfscat',str(image),'/$Bitmap')
    _,state,table,lcns,shape=pr.wrapped_inputs(seed,fixture['ids'])
    target,root,pages=state
    assert target==mft[(file//4)*B:(file//4+1)*B] and root==mft[B:2*B]
    roles=[(0,0x80,b''),(0,0xb0,b''),(1,0x80,b''),(2,0x80,b''),
           (6,0x80,b''),(10,0x80,b''),(file,0x80,b''),(reserve,0x80,b''),
           (control,0x80,b''),(5,0xa0,I30)]
    protected=intervals(mft,roles,volume)
    counters,named=exhaustive(mft,mb,vb,protected,volume)
    assert '$Bad' in named and '$SDS' in named
    lay=[file,u(rec(file),16,'H'),parent,u(rec(parent),16,'H'),volume,
         reserve,u(rec(reserve),16,'H'),control,u(rec(control),16,'H')]
    serial=DOMAIN+b''.join(q(x)for x in lay)
    for tag,val in [(1,boot),(2,mft),(3,mb),(4,vb),(5,mirror),(6,up),(7,log),(8,ctl)]:
        serial+=field(tag,val)
    serial+=q(9)+q(len(lcns))+b''.join(q(l)+field(10,p)for l,p in zip(lcns,pages))
    pin=hashlib.sha256(serial).digest()
    run=subprocess.run([str(trace)],input=pin+serial,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
    observed={};spans={};workspace=None
    for line in run.stderr.decode().splitlines():
        p0,stage,*numbers=line.split()
        if p0=='STATE':observed[stage]=tuple(map(int,numbers));spans[stage]=[]
        elif p0=='WORKSPACE':
            assert stage=='sizes';workspace=tuple(map(int,numbers));assert len(workspace)==5
        else:
            assert p0=='SPAN';spans[stage].append(tuple(map(int,numbers)))
    assert workspace is not None
    out=[];expected_mft=mft;g0=mirror;stats=[]
    for stage,ticks,dirty in [('dirty',TIMES[0],True),('clean',TIMES[1],False)]:
        state,info=pr.one(*state,file,table,ticks)
        g0=guard(g0,dirty)
        x=bytearray(expected_mft);x[:B]=g0
        at=(file//4)*B;x[at:at+B]=state[0]
        at=(parent//4)*B;x[at:at+B]=state[1]
        expected_mft=bytes(x)
        assert exhaustive(expected_mft,mb,vb,protected,volume)==(counters,named)
        out.append(expected_mft+g0+b''.join(state[2]))
        stats.append(info)
        assert observed[stage]==counters+(info['keys'],len(lcns),0)
        assert sorted(spans[stage])==sorted(protected)
    assert observed['initial']==counters+(stats[0]['keys'],len(lcns),1)
    assert sorted(spans['initial'])==sorted(protected)
    assert run.stdout==b''.join(out) and image.read_bytes()==seed
    return dict(case=density,seed_sha256=sha(seed),external_pin_sha256=pin.hex(),
      pin_payload_bytes=len(serial),mft_records=counters[0],allocated_records=counters[1],
      nonresident_streams=counters[2],physical_runs=counters[3],sparse_runs=counters[4],
      protected_spans=counters[5],protected_clusters=counters[6],alias_comparisons_per_pass=counters[7],
      other_named_bystanders=named,index_blocks=len(lcns),i30_keys=stats[0]['keys'],
      all_protected_spans=[list(x)for x in protected],states=['initial','dirty_candidate','clean_candidate'],
      exact_candidate_bytes=len(run.stdout),native_data_readback=True,whole_seed_unchanged=True,
      hash_pin_checked=True,all_owner_census_python_comparison=True,
      workspace_bytes=dict(zip(["admission","protected_spans","candidate_parent","candidate_guard","candidate_output"],workspace)))
def main():
    arg=argparse.ArgumentParser(description=__doc__);arg.add_argument('--trace',type=Path,required=True)
    args=arg.parse_args();trace=args.trace.resolve();assert trace.is_file() and not trace.is_symlink() and os.geteuid()!=0
    vs,rs=sm.rg.payload();data=vs[0];reserve=rs[:2048*B]
    with tempfile.TemporaryDirectory(prefix='rntfs-direct-native-authority-')as tmp:
        base=Path(tmp)
        for density,num in [('sparse',0),('dense',1024)]:
            pth=base/density;pth.mkdir()
            fixture=sm.gate.prep(pth,True,[data]*3,reserve,0,bystanders=num)
            print('DIRECT_AUTHORITY '+json.dumps(observe(fixture,trace,data,reserve,density)),flush=True)
if __name__=='__main__':main()
