#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Generate the actual #103 synthetic fixtures, then run a memory-only C owner test."""
import argparse,importlib.util,json,os,struct,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
S=H.parent/'standard-concurrency-audit'
spec=importlib.util.spec_from_file_location('fixture',S/'fixture.py')
f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
def req(ok,msg):
    if not ok:raise ValueError(msg)
def manifest(v,ts,out,ref):
    # Independent parsed facts from #103; native tools have checked the
    # paths, identities, streams, maps and index/bitmap bytes. Claim in
    # the C test is a separate copy of the exact fact shape.
    p=f.p
    common={0,v.file_group(0),v.file_group(5),v.file_group(6),v.file_group(10),v.mirr,ts[0]['root_leaf']}
    for z in (v.mb,v.va,p.one(v.records[10][1],0x80)):common|=f.setruns(z)
    guard=(v.file_group(3),v.mirr)
    def row(x):return ' '.join(map(str,x))+'\n'
    s=row([p.u(v.raw,72,'Q'),len(common),*guard,*sorted(common)])
    for t in ts:
        s+=row([t['ino'],t['parent'],t['bytes'],t['seq'],t['parent_seq'],t['file_group'],t['parent_group'],
                t['leaf'],t['root_leaf'],t['raw']['id'],v.owned[t['leaf']][3],len(t['data_runs']),len(t['reads'])])
        for r in t['data_runs']:s+=row(r)
        s+=row(sorted(t['reads']))
    s+=row([len(v.owned)])
    for lc,(ino,ty,name,aid) in sorted(v.owned.items()):
        s+=row([lc,ino,ty,aid,0 if not name else (1 if name=='$I30' else 2)])
    out.write_text(s)
    groups=sorted(set(guard)|ts[0]['reads']|ts[1]['reads'])
    # Reference bytes extracted in a distinct pass from authoritative raw
    # census. C reads the independently opened image only via read-only FD.
    ref.write_bytes(struct.pack('<I',len(groups))+b''.join(struct.pack('<I',lc)+v.raw[lc*f.P:(lc+1)*f.P] for lc in groups))
def main():
    q=argparse.ArgumentParser()
    for x in ('tools','lib','include'):q.add_argument('--'+x,type=Path,required=True)
    q.add_argument('--sanitize',action='store_true');a=q.parse_args()
    tools=a.tools.resolve();lib=a.lib.resolve();inc=a.include.resolve()
    env=os.environ.copy();env['LD_LIBRARY_PATH']=str(lib)
    req('2026.11.30' in f.tcmd(tools,env,'mkntfs','--version').decode(),'native tool version')
    with tempfile.TemporaryDirectory() as temp:
        d=Path(temp);make=d/'make_dirs';test=d/'test'
        subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-I'+str(inc),'-L'+str(lib),'-o',str(make),str(S/'make_dirs.c'),'-lntfs-3g'],check=True)
        args=['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-pthread']
        if a.sanitize:args+=['-fsanitize=address,undefined','-fno-sanitize-recover=all','-g']
        subprocess.run(args+['-o',str(test),str(H/'owner.c'),str(H/'test.c')],check=True)
        pa=bytes((i*37+3)%251 for i in range(f.P))*4096;pb=bytes((i*19+5)%253 for i in range(f.P))*4096
        (d/'a.bin').write_bytes(pa);(d/'b.bin').write_bytes(pb)
        result={}
        for mode in ('interleaved','parents-first'):
            img=d/(mode+'.ntfs')
            with img.open('xb') as o:o.truncate(128*1024*1024)
            req(img.is_file() and not img.is_symlink() and img.stat().st_nlink==1 and img.stat().st_size==128*1024*1024,'generated image only')
            f.tcmd(tools,env,'mkntfs','-F','-Q','-T','-c4096','-s512','-L','ROAD-2TARGET',img)
            subprocess.run([str(make),str(img),mode],env=env,check=True)
            f.tcmd(tools,env,'ntfscp',img,d/'a.bin','/cohort-A/zz-target-A.bin')
            f.tcmd(tools,env,'ntfscp',img,d/'b.bin','/cohort-B/zz-target-B.bin')
            before=__import__('hashlib').sha256(img.read_bytes()).digest()
            v=f.Volume(img.read_bytes());ts=[v.target(l) for l in ('A','B')]
            for t,l,payload in zip(ts,('A','B'),(pa,pb)):req(f.actual_oracle(img,v,t,l,tools,env,payload),'native tool oracle')
            req(f.tcmd(tools,env,'ntfscat','-a','0xb0','-i','0',img)==v.mbits and f.tcmd(tools,env,'ntfscat','-a','0x80','-i','6',img)==v.vbits,'native bitmap oracle')
            raw_summary=f.summarize(v,ts)
            req(json.loads(json.dumps(raw_summary))==json.loads((S/'fixture-results.json').read_text())['results'][mode],
                'exact #103 native evidence reproduced')
            m=d/'facts.txt';r=d/'reference.bin';manifest(v,ts,m,r);del v
            o=subprocess.run([str(test),str(img),str(m),str(r),mode],check=True,capture_output=True,text=True)
            result[mode]=json.loads(o.stdout)
            req(__import__('hashlib').sha256(img.read_bytes()).digest()==before,'synthetic image unchanged by prototype')
    print(json.dumps(dict(scope='actual native registration + host-memory expected ownership/lease tests only; no runtime or device writes',results=result),sort_keys=True,indent=2))
if __name__=='__main__':main()
