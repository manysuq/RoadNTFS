#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual native enrollment, parser, FFI and pure serialized VFS adapter.
Only freshly generated regular synthetic files. All candidate successors
remain in memory; no device write callbacks may succeed."""
import argparse,hashlib,importlib.util,json,os,struct,subprocess,tempfile,zlib,shutil
from pathlib import Path
H=Path(__file__).resolve().parent
def mod(name,p):
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
old=mod('v2run',H.parent/'standard-two-target-rust'/'run.py');f=old.f;pr=old.pr;ar=old.ar
stage=mod('e2stage',H/'stage.py')
P=4096;R=1024;DATA=16*1024*1024;RES=8*1024*1024;EN=256+512+6*P+4
q=lambda *x:struct.pack('<'+'Q'*len(x),*x)
def hdr(v,ts,reserve,control):
    seq=lambda n:f.p.u(v.records[n][0],16,'H')
    out=q(3,seq(5),reserve,seq(reserve),control,seq(control),DATA,RES)
    for t in ts:out+=q(t['ino'],t['seq'],t['parent'],t['parent_seq'],32768)
    return out
old.DOMAIN=b'ROADNTFS-ST2-FULL-GRANT-E2-V3\0';old.header=hdr
def envelope(v,ts,reserve,control):
    seq=lambda n:f.p.u(v.records[n][0],16,'H')
    ca=f.p.one(v.records[control][1],0x80)
    assert ca['runs'][0][0]==0 and len(ca['runs'])==1 and ca['runs'][0][2]==38
    ctl=ca['runs'][0][1]
    ids=[ts[0]['ino'],ts[1]['ino'],reserve,control,ts[0]['parent'],ts[1]['parent']]
    groups=[v.file_group(n) for n in ids[:3]]
    sites=[v.file_group(control),v.file_group(3),v.mirr,*groups]
    assert len(set(sites))==len(sites)
    hints=[f.p.one(v.records[n][1],0x80)['runs'][0][1]*P for n in ids[:3]]
    head=b'ST2ENR01'+struct.pack('<II',3,EN)+q(128*1024*1024,DATA,RES,ctl*P,sites[0]*P,sites[1]*P,sites[2]*P)
    head+=q(*ids)+q(*(seq(n)for n in ids))+q(seq(5))+q(*hints)+q(*(g*P for g in groups))
    assert len(head)==224
    cookie=hashlib.sha256(head+v.raw[:512]).digest()
    wire=head+cookie+v.raw[:512]+b''.join(v.raw[l*P:(l+1)*P]for l in sites)
    assert len(wire)==EN-4
    wire+=struct.pack('<I',zlib.crc32(wire))
    ctlbytes=bytearray(38*P)
    for i,magic in [(0,b'ST2HD001'),(1,b'ST2HD001'),(4,b'ST2MD001'),(5,b'ST2MD001'),(8,b'ST2CK001'),(9,b'ST2CK001')]:
        b=magic+cookie+bytes(P-4-40);b+=struct.pack('<I',zlib.crc32(b));ctlbytes[i*P:(i+1)*P]=b
    ctlbytes[16*P:16*P+EN]=wire
    return bytes(ctlbytes),wire,ctl
def generate(d,mode,tools,make,env):
    img=d/(mode+'.ntfs')
    with img.open('xb') as x:x.truncate(128*1024*1024)
    assert img.is_file()and not img.is_symlink()and img.stat().st_nlink==1 and img.stat().st_size==128*1024*1024
    f.tcmd(tools,env,'mkntfs','-F','-Q','-T','-c4096','-s512','-L','ROAD-2TARGET',img)
    subprocess.run([str(make),str(img),mode],env=env,check=True)
    pa=bytes((i*37+3)%251 for i in range(P))*4096;pb=bytes((i*19+5)%253 for i in range(P))*4096
    reserve_payload=bytes((i*13+1)%247 for i in range(P))*2048
    for name,payload,path in [('a',pa,'/cohort-A/zz-target-A.bin'),('b',pb,'/cohort-B/zz-target-B.bin'),
        ('reserve',reserve_payload,'/lab-reserved.bin')]:
        file=d/name;file.write_bytes(payload);f.tcmd(tools,env,'ntfscp',img,file,path)
    v=f.Volume(img.read_bytes());reserve=v.lookup(5,'lab-reserved.bin')[0];del v
    # Match the old physically separate native reserve/control FILE groups.
    (d/'pad').write_bytes(b'x')
    for j in range(3-reserve%4):f.tcmd(tools,env,'ntfscp',img,d/'pad',f'/p{j}')
    (d/'control').write_bytes(bytes(38*P));f.tcmd(tools,env,'ntfscp',img,d/'control','/lab-control.bin')
    v=f.Volume(img.read_bytes());ts=[v.target(l) for l in ('A','B')];control=v.lookup(5,'lab-control.bin')[0]
    ctlbytes,en,ctl=envelope(v,ts,reserve,control)
    # This is exclusively initial seed preparation on the fresh regular
    # synthetic image, as with old RTL5 enrollment. Exact already allocated
    # native control extent, no metadata/home modification, never device.
    before_mft=v.read_attr(v.ma);guard=v.raw[v.file_group(3)*P:(v.file_group(3)+1)*P]
    assert v.read_attr(f.p.one(v.records[control][1],0x80))==bytes(38*P)
    with img.open('r+b') as out:
        s=os.fstat(out.fileno());ls=img.lstat()
        assert s.st_ino==ls.st_ino and s.st_dev==ls.st_dev and s.st_nlink==1 and s.st_size==128*1024*1024 and not img.is_symlink()
        out.seek(ctl*P);assert out.write(ctlbytes)==len(ctlbytes)
    del v
    v=f.Volume(img.read_bytes());ts=[v.target(l) for l in ('A','B')]
    assert v.read_attr(v.ma)==before_mft and v.raw[v.file_group(3)*P:(v.file_group(3)+1)*P]==guard
    assert envelope(v,ts,reserve,control)==(ctlbytes,en,ctl)
    for t,l,payload in zip(ts,('A','B'),(pa,pb)):assert f.actual_oracle(img,v,t,l,tools,env,payload)
    for i,path,payload in [(reserve,'/lab-reserved.bin',reserve_payload),(control,'/lab-control.bin',ctlbytes)]:
        a=f.p.one(v.records[i][1],0x80);assert a['size']==a['alloc']==a['init']==len(payload)
        assert f.tcmd(tools,env,'ntfscat',img,path)==v.read_attr(a)==payload
    assert f.tcmd(tools,env,'ntfscat','-a','0xb0','-i','0',img)==v.mbits and f.tcmd(tools,env,'ntfscat','-a','0x80','-i','6',img)==v.vbits
    return img,v,ts,reserve,control,en
def oracle(v,ts,ls,pages,parents,up):
    table=struct.unpack('<65536H',up);g=v.file_group(3);m=v.mirr;out=[]
    def guard(d):pages[g]=pages[m]=ar.guard(pages[g],d);out.append(b''.join(pages[l]for l in ls))
    guard(True)
    for t,i in [(0,1),(1,3),(0,5),(0,5),(1,7)]:
        desc=ts[t];a=v.file_group(desc['ino']);b=v.file_group(desc['parent']);lcns=[l for l,_ in parents[t]]
        state,info=pr.one(pages[a],pages[b],[pages[l]for l in lcns],desc['ino'],table,(135000000000000000+i,)*2)
        assert info['node']>=0 and state[1]==pages[b]
        pages[a]=state[0]
        for l,p in zip(lcns,state[2]):pages[l]=p
        out.append(b''.join(pages[l]for l in ls))
    guard(False);return b''.join(out)
def main():
    a=argparse.ArgumentParser()
    for x in ('tools','lib','include','rustc'):a.add_argument('--'+x,type=Path,required=True)
    a.add_argument('--checked',action='store_true');args=a.parse_args()
    tools=args.tools.resolve();lib=args.lib.resolve();inc=args.include.resolve();rust=args.rustc.resolve()
    env=os.environ.copy();env['LD_LIBRARY_PATH']=str(lib)
    assert '2026.11.30' in f.tcmd(tools,env,'mkntfs','--version').decode()
    version=subprocess.check_output([rust,'--version'],text=True).strip()
    flags=['--edition=2021','-O']+(['-C','overflow-checks=yes','-C','debug-assertions=yes'] if args.checked else [])
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp);s=d/'stage';stage.stage(s);baseline=d/'old';stage.v2.old.stage(baseline);stage.v2.verify_old(baseline)
        for tree in (baseline,s):
            shutil.copyfile(H.parent/'standard-two-target-rust'/'root_probe.rs',tree/'root_probe.rs')
            subprocess.run([rust,*flags,str(tree/'root_probe.rs'),'-o',str(tree/'root')],check=True)
            subprocess.run([rust,*flags,'--test',str(tree/'direct_native/lib.rs'),'-o',str(tree/'native_tests')],check=True)
            expected_tests=16 if tree==baseline else 17
            assert f'{expected_tests} passed; 0 failed' in subprocess.check_output([tree/'native_tests','--test-threads=1'],text=True)
        make=d/'make_dirs';subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-I'+str(inc),'-L'+str(lib),'-o',str(make),str(H.parent/'standard-concurrency-audit'/'make_dirs.c'),'-lntfs-3g'],check=True)
        obj=d/'adapter.o';subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-DST2_HOST','-c',str(H/'adapter.c'),'-o',str(obj)],check=True)
        subprocess.run(['ar','rcs',str(d/'libst2adapter.a'),str(obj)],check=True)
        # Production-like typecheck without host lifecycle publication API.
        subprocess.run([rust,*flags,'--crate-type','rlib','--emit=metadata',str(s/'parser.rs'),'-o',str(d/'parser.rmeta')],check=True)
        # Actual parser in a distinct report-only process. Source handle is
        # closed after capture; the CPU phase has no old E2 owner symbols.
        frozen_source=s/'snapshot_parser.rs'
        frozen_source.write_text((s/'parser.rs').read_text()+'\n'+(H/'frozen_ro.rs').read_text())
        frozen=d/'frozen-ro'
        subprocess.run([rust,*flags,'--cfg','st2_snapshot',str(frozen_source),'-o',str(frozen)],check=True)
        symbols={line.split()[-1] for line in subprocess.check_output(['nm','--defined-only',frozen],text=True).splitlines() if line.split()}
        assert 'rntfs_st2_verify_ro' in symbols and not any('rntfs_st2_'+n in symbols for n in ('init','release','prepare','borrow','map','offer'))
        # Same actual parser, read-only host callbacks and pure C adapter.
        p=s/'parser.rs';p.write_text(p.read_text()+'\n'+(H/'host.rs').read_text())
        exe=d/'host';subprocess.run([rust,*flags,'--cfg','st2_host','-L','native='+str(d),'-l','static=st2adapter',str(p),'-o',str(exe)],check=True)
        result={}
        for mode in ('interleaved','parents-first'):
            img,v,ts,reserve,control,en=generate(d,mode,tools,make,env)
            original=hashlib.sha256(v.raw).digest();wire,ls,pages,roots,parents,up=old.make_wire(v,ts,reserve,control)
            pin=hashlib.sha256(wire).hexdigest();epin=hashlib.sha256(en).hexdigest()
            seed=d/'seed';seed.write_bytes(wire);ref=d/'oracle'
            if mode=='parents-first':
                ri,ro=old.root_probe(v,reserve,roots,up);r=d/'root-input';r.write_bytes(ri)
                assert subprocess.check_output([baseline/'root',r])==subprocess.check_output([s/'root',r])==ro
                ref.write_bytes(oracle(v,ts,ls,pages,parents,up))
            expected=dict(groups=len(ls),allocated=len(v.owned),
                target=[v.file_group(t['ino'])for t in ts],parent=[v.file_group(t['parent'])for t in ts],
                leaf=[t['leaf']for t in ts])
            del v
            qf=subprocess.run([frozen,img,seed,pin,epin],capture_output=True,text=True)
            if mode=='parents-first':
                assert qf.returncode==0,qf.stderr
                observed=json.loads(qf.stdout)
                assert all(observed[k]==value for k,value in expected.items()),(observed,expected)
                assert observed['verified_groups']==len(ls) and observed['captured_bytes']==len(ls)*P
                assert not any(observed[x] for x in ('out_of_set','forbidden_callback','hash_unknown'))
                result['frozen-readonly']=observed
                wrong='0'*64 if pin!='0'*64 else '1'*64
                denied=subprocess.run([frozen,img,seed,wrong,epin],capture_output=True,text=True)
                assert denied.returncode==1 and 'seed pin or identity' in denied.stderr
            else:
                assert qf.returncode==1 and 'rc=-129' in qf.stderr and 'out_of_set=0 forbidden_callback=0 hash_unknown=0' in qf.stderr,qf.stderr
            assert hashlib.sha256(img.read_bytes()).digest()==original
            o=subprocess.check_output([exe,img,seed,pin,epin,mode,ref],text=True);result[mode]=json.loads(o)
            assert hashlib.sha256(img.read_bytes()).digest()==original
            if mode=='parents-first':
                # Independently pin malformed but natively allocated controls.
                native=f.Volume(img.read_bytes());target=[native.target(x)for x in ('A','B')]
                _,_,ctl=envelope(native,target,reserve,control);del native
                for variant in ('bad-control','bad-enrollment'):
                    bad=bytearray(img.read_bytes());at=ctl*P
                    if variant=='bad-control':bad[at+37*P+5]=1
                    else:
                        e=bytearray(bad[at+16*P:at+16*P+EN]);struct.pack_into('<Q',e,72,struct.unpack_from('<Q',e,72)[0]+1)
                        struct.pack_into('<I',e,EN-4,zlib.crc32(e[:-4]));bad[at+16*P:at+16*P+EN]=e
                    bi=d/(variant+'.ntfs')
                    with bi.open('xb') as out:out.write(bad)
                    before=hashlib.sha256(bad).digest();v=f.Volume(bytes(bad));del bad
                    ts2=[v.target(l)for l in ('A','B')];wire,_,_,_,_,_=old.make_wire(v,ts2,reserve,control)
                    en2=v.raw[at+16*P:at+16*P+EN];del v
                    seed.write_bytes(wire)
                    o=subprocess.check_output([exe,bi,seed,hashlib.sha256(wire).hexdigest(),hashlib.sha256(en2).hexdigest(),variant,ref],text=True)
                    result[variant]=json.loads(o);assert hashlib.sha256(bi.read_bytes()).digest()==before
        # Conventional, separately generated native directory with many
        # INDX children. Not an E2-enrolled image or a write-path test.
        maker=(H.parent/'standard-concurrency-audit'/'make_dirs.c').read_text()
        assert maker.count('i<12')==1 and maker.count('entry-%02u-')==1
        source=d/'make_wide.c';source.write_text(maker.replace('i<12','i<256').replace('entry-%02u-','entry-%04u-'))
        wide_maker=d/'make_wide'
        subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-I'+str(inc),'-L'+str(lib),'-o',str(wide_maker),str(source),'-lntfs-3g'],check=True)
        wide=d/'wide-readonly.ntfs'
        with wide.open('xb') as x:x.truncate(128*1024*1024)
        assert wide.is_file() and not wide.is_symlink() and wide.stat().st_nlink==1
        f.tcmd(tools,env,'mkntfs','-F','-Q','-T','-c4096','-s512','-L','ROAD-WIDE-RO',wide)
        subprocess.run([str(wide_maker),str(wide),'parents-first'],env=env,check=True)
        rows=[]
        for line in f.tcmd(tools,env,'ntfsls','-a','-i','-p','/cohort-A',wide).decode().splitlines():
            ino,name=line.strip().split(maxsplit=1)
            if int(ino)>=16 and name not in ('.','..'):rows.append((int(ino),name))
        assert len(rows)==257
        rows.sort(key=lambda x:x[1].casefold())
        listing=d/'wide-listing';listing.write_text(''.join(f'{i}\t{name}\n' for i,name in rows))
        before=hashlib.sha256(wide.read_bytes()).digest()
        result['wide-readonly']=json.loads(subprocess.check_output([exe,wide,seed,'-','-','wide-readonly',listing],text=True))
        assert hashlib.sha256(wide.read_bytes()).digest()==before
        print(json.dumps(dict(scope='actual native initial enrollment + actual Rust parser + off-stack FFI + pure C adapter, host-only private candidate, no writer or QEMU',rust=version,actual_native_tests_old_new=[16,17],single_target_root_exact_epochs=2,results=result),sort_keys=True,indent=2))
if __name__=='__main__':main()
