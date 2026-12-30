#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual native staged Rust + independent decoded full-wire reference.
Only new regular synthetic files; never mounts kernel filesystem or writes
an actual test successor to an image. Output exact candidate bytes in memory."""
import argparse,hashlib,importlib.util,json,os,shutil,struct,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
def mod(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
f=mod('f',H.parent/'standard-concurrency-audit'/'fixture.py')
pr=mod('pr',H.parent/'standard-direct-parent'/'reference.py')
ar=mod('ar',H.parent/'standard-direct-authority'/'reference.py')
stage=mod('stage',H/'stage.py')
P=f.P;R=f.R;DATA=16*1024*1024
DOMAIN=b'ROADNTFS-ST2-FULL-GRANT-V2\0';CONTROL=b'ROADNTFS-ST2-RESEARCH-CONTROL-V2\0'
q=lambda *x:struct.pack('<'+'Q'*len(x),*x)
def field(tag,b):return q(tag,len(b))+b
def idxs(v,owner):
    a=f.p.one(v.records[owner][1],0xa0,'$I30');x=v.read_attr(a)
    ls=[l+j for _,l,n in a['runs'] for j in range(n)]
    assert len(x)==len(ls)*P
    return [(l,x[i*P:(i+1)*P]) for i,l in enumerate(ls)]
def groups(v,ino):return v.raw[v.file_group(ino)*P:(v.file_group(ino)+1)*P]
def header(v,ts,reserve,control):
    seq=lambda i:f.p.u(v.records[i][0],16,'H')
    out=q(2,seq(5),reserve,seq(reserve),control,seq(control),DATA)
    for t in ts:out+=q(t['ino'],t['seq'],t['parent'],t['parent_seq'],32768)
    return out
def make_wire(v,ts,reserve,control):
    base=v.records
    up=f.p.one(base[10][1],0x80);log=f.p.one(base[2][1],0x80);ctl=f.p.one(base[control][1],0x80);mir=f.p.one(base[1][1],0x80)
    roots=idxs(v,5);parents=[idxs(v,t['parent']) for t in ts]
    wire=DOMAIN+header(v,ts,reserve,control)
    arrays=(v.raw[:512],v.read_attr(v.ma),v.mbits,v.vbits,v.read_attr(mir),v.read_attr(up),v.read_attr(log),v.read_attr(ctl))
    for i,b in enumerate(arrays,1):wire+=field(i,b)
    for tag,pages in [(9,roots),(11,parents[0]),(13,parents[1])]:
        wire+=q(tag,len(pages))+b''.join(q(l)+field(tag+1,b) for l,b in pages)
    ls={0}
    for a in (v.ma,v.mb,v.va,mir,up,log,ctl,f.p.one(base[5][1],0xa0,'$I30'),
              *[f.p.one(base[t['parent']][1],0xa0,'$I30') for t in ts]):ls|=f.setruns(a)
    ls=sorted(ls);pages={l:v.raw[l*P:(l+1)*P] for l in ls}
    wire+=q(15,len(ls))+b''.join(q(l)+field(16,pages[l]) for l in ls)
    return wire,ls,pages,roots,parents,arrays[5]
def independent_oracle(v,ts,ls,pages,parents,up):
    table=struct.unpack('<65536H',up);g=v.file_group(3);m=v.mirr;out=[]
    assert pages[g]==pages[m]
    def guard(d):pages[g]=pages[m]=ar.guard(pages[g],d);out.append(b''.join(pages[l] for l in ls))
    guard(True)
    for t,i in [(0,1),(1,3),(0,5),(0,5),(1,7)]:
        desc=ts[t];a=v.file_group(desc['ino']);b=v.file_group(desc['parent']);lcns=[l for l,_ in parents[t]]
        state,info=pr.one(pages[a],pages[b],[pages[l]for l in lcns],desc['ino'],table,(135000000000000000+i,135000000000000001+i))
        assert info['node']>=0 and state[1]==pages[b]
        pages[a]=state[0]
        for l,p in zip(lcns,state[2]):pages[l]=p
        out.append(b''.join(pages[l] for l in ls))
    guard(False)
    return b''.join(out)
def root_probe(v,reserve,roots,up):
    seq=lambda i:f.p.u(v.records[i][0],16,'H')
    table=struct.unpack('<65536H',up)
    a=groups(v,reserve);b=groups(v,5)
    input=q(reserve,seq(reserve),5,seq(5),32768,len(roots))+a+b+up+b''.join(q(l)+p for l,p in roots)
    state=(a,b,[p for l,p in roots]);out=[]
    for i in [1,5]:
        state,info=pr.one(*state,reserve,table,(135000000000000000+i,135000000000000001+i));assert info['node']>=0
        out.append(state[0]+state[1]+b''.join(state[2]))
    return input,b''.join(out)
def generate(d,mode,tools,lib,make,env):
    img=d/(mode+'.ntfs')
    with img.open('xb') as x:x.truncate(128*1024*1024)
    assert img.is_file()and not img.is_symlink()and img.stat().st_nlink==1 and img.stat().st_size==128*1024*1024
    f.tcmd(tools,env,'mkntfs','-F','-Q','-T','-c4096','-s512','-L','ROAD-2TARGET',img)
    subprocess.run([str(make),str(img),mode],env=env,check=True)
    pa=bytes((i*37+3)%251 for i in range(P))*4096;pb=bytes((i*19+5)%253 for i in range(P))*4096
    res=bytes((i*13+1)%247 for i in range(P))*4096
    for name,payload,path in [('a',pa,'/cohort-A/zz-target-A.bin'),('b',pb,'/cohort-B/zz-target-B.bin'),
        ('reserve',res,'/lab-reserved.bin'),('control',bytes(38*P),'/lab-control.bin')]:
        file=d/name;file.write_bytes(payload);f.tcmd(tools,env,'ntfscp',img,file,path)
    v=f.Volume(img.read_bytes());ts=[v.target(l) for l in ('A','B')];reserve=v.lookup(5,'lab-reserved.bin')[0];control=v.lookup(5,'lab-control.bin')[0]
    value=CONTROL+header(v,ts,reserve,control);value=value.ljust(38*P,b'\0');del v
    (d/'control').write_bytes(value);f.tcmd(tools,env,'ntfscp',img,d/'control','/lab-control.bin')
    v=f.Volume(img.read_bytes());ts=[v.target(l) for l in ('A','B')]
    assert reserve==v.lookup(5,'lab-reserved.bin')[0] and control==v.lookup(5,'lab-control.bin')[0]
    assert value==CONTROL+header(v,ts,reserve,control)+bytes(38*P-len(CONTROL)-len(header(v,ts,reserve,control)))
    for t,l,payload in zip(ts,('A','B'),(pa,pb)):assert f.actual_oracle(img,v,t,l,tools,env,payload)
    for i,path,payload in [(reserve,'/lab-reserved.bin',res),(control,'/lab-control.bin',value)]:
        a=f.p.one(v.records[i][1],0x80);assert a['size']==a['alloc']==a['init']==len(payload)
        assert f.tcmd(tools,env,'ntfscat',img,path)==v.read_attr(a)==payload
    assert f.tcmd(tools,env,'ntfscat','-a','0xb0','-i','0',img)==v.mbits and f.tcmd(tools,env,'ntfscat','-a','0x80','-i','6',img)==v.vbits
    return img,v,ts,reserve,control
def main():
    a=argparse.ArgumentParser()
    for x in ('tools','lib','include','rustc'):a.add_argument('--'+x,type=Path,required=True)
    a.add_argument('--checked',action='store_true');args=a.parse_args();tools=args.tools.resolve();lib=args.lib.resolve();inc=args.include.resolve();rust=args.rustc.resolve()
    env=os.environ.copy();env['LD_LIBRARY_PATH']=str(lib)
    assert '2026.11.30' in f.tcmd(tools,env,'mkntfs','--version').decode()
    version=subprocess.check_output([rust,'--version'],text=True).strip()
    flags=['--edition=2021','-O']+(['-C','overflow-checks=yes','-C','debug-assertions=yes'] if args.checked else [])
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp);old=d/'old';new=d/'new';stage.old.stage(old);stage.verify_old(old);stage.stage(new)
        make=d/'make_dirs';subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-I'+str(inc),'-L'+str(lib),'-o',str(make),str(H.parent/'standard-concurrency-audit'/'make_dirs.c'),'-lntfs-3g'],check=True)
        for directory in (old,new):
            shutil.copyfile(H/'root_probe.rs',directory/'root_probe.rs')
            subprocess.run([rust,*flags,str(directory/'root_probe.rs'),'-o',str(directory/'root')],check=True)
            subprocess.run([rust,*flags,'--test',str(directory/'direct_native/lib.rs'),'-o',str(directory/'native-tests')],check=True)
            report=subprocess.check_output([directory/'native-tests','--test-threads=1'],text=True);assert '16 passed; 0 failed' in report
        shutil.copyfile(H/'test.rs',new/'test.rs')
        subprocess.run([rust,*flags,str(new/'test.rs'),'-o',str(new/'v2')],check=True)
        result={}
        for mode in ('interleaved','parents-first'):
            img,v,ts,reserve,control=generate(d,mode,tools,lib,make,env)
            raw_hash=hashlib.sha256(v.raw).digest();wire,ls,pages,roots,parents,up=make_wire(v,ts,reserve,control)
            pin=hashlib.sha256(wire).hexdigest();seed=d/'seed';seed.write_bytes(wire)
            oracle=d/'oracle'
            if mode=='parents-first':
                ri,ro=root_probe(v,reserve,roots,up);r=d/'root-input';r.write_bytes(ri)
                assert subprocess.check_output([old/'root',r])==subprocess.check_output([new/'root',r])==ro
                oracle.write_bytes(independent_oracle(v,ts,ls,pages,parents,up))
            del v
            o=subprocess.check_output([new/'v2',seed,pin,mode,oracle],text=True);result[mode]=json.loads(o)
            assert hashlib.sha256(img.read_bytes()).digest()==raw_hash
        print(json.dumps(dict(scope='actual staged native Rust metadata producer + full synthetic V2 grant + independent byte-level native oracle, no disk writes or QEMU',rust=version,old_host_tests=16,new_host_tests=16,root_old_new_python_exact_epochs=2,results=result),sort_keys=True,indent=2))
if __name__=='__main__':main()
