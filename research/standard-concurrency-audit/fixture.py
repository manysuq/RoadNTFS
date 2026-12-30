#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual two-target NTFS placement-only fixtures, not a Standard RW grant."""
import argparse,hashlib,importlib.util,json,os,re,struct,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('placement_ref',H.parent/'native-si-ledger-placement'/'placement.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
P=p.P;R=p.R;B=p.B;SIZE=16*1024*1024
def req(v,m):
    if not v:raise ValueError(m)
def setruns(a):
    req(a['non'],'expected allocated nonresident')
    return {lc+i for v,lc,n in a['runs'] if lc is not None for i in range(n)}
class Volume(p.Image):
    """Reuse independently tested low-level wire routines; parameterize the
    census for the different 128 MiB fixture and actual target paths."""
    def __init__(self,raw):
        req(len(raw)==128*1024*1024,'new synthetic 128MiB image');self.raw=raw
        b=raw[:B];req(b[3:11]==b'NTFS    ' and p.u(b,11,'H')==B and b[13]==8 and p.u(b,64,'b')==-10 and p.u(b,68,'b')==1 and raw[-B:]==b,'boot/backup geometry')
        self.size=p.u(b,40,'Q')//8;req(self.size==32767,'volume clusters')
        self.mft_lcn=p.u(b,48,'Q');self.mirr=p.u(b,56,'Q')
        q=p.fix(raw[self.mft_lcn*P:self.mft_lcn*P+R],b'FILE');aa=p.attrs(q)
        self.ma=p.one(aa,0x80);self.mb=p.one(aa,0xb0)
        req(self.ma['non'] and self.ma['runs'][0][1]==self.mft_lcn and self.ma['init']%R==0,'native MFT mapping')
        self.nrec=self.ma['init']//R;self.mbits=self.read_attr(self.mb)
        req(90<=self.nrec<=4096 and self.nrec<=len(self.mbits)*8 and not any(p.bit(self.mbits,i) for i in range(self.nrec,len(self.mbits)*8)),'MFT bitmap range')
        self.records={};self.all_raw={};self.owned={}
        for i in range(self.nrec):
            r=self.read_stream(self.ma,i*R,R);allocated=p.bit(self.mbits,i)
            if r==bytes(R):req(not allocated,'allocated empty FILE');continue
            f=p.fix(r,b'FILE');req(bool(p.u(f,22,'H')&1)==allocated,'MFT bitmap/FILE')
            if not allocated:continue
            req(p.u(f,44,'I')==i and p.u(f,16,'H') and p.u(f,32,'Q')==0,'base FILE identity')
            aa=p.attrs(f);req(not any(a['ty']==0x20 for a in aa),'no attribute-list/extension support')
            self.records[i]=(f,aa);self.all_raw[i]=r
        mirror=p.one(self.records[1][1],0x80);req(mirror['runs']==[(0,self.mirr,1)] and mirror['init']==P and self.read_attr(mirror)==b''.join(self.all_raw[i] for i in range(4)),'MFTMirr raw')
        self.va=p.one(self.records[6][1],0x80);self.vbits=self.read_attr(self.va)
        req(self.size<=len(self.vbits)*8,'volume bitmap')
        for i,(f,aa) in self.records.items():
            for a in aa:
                if not a['non']:continue
                req(a['flags']==0 and a['cu']==0,'unsupported nonresident flags')
                for v,lc,n in a['runs']:
                    if lc is None: req(i==8 and a['ty']==0x80 and a['name']=='$Bad' and a['init']==0,'unexpected sparse run');continue
                    req(0<=lc<lc+n<=self.size,'extent bounds')
                    for c in range(lc,lc+n):
                        req(p.bit(self.vbits,c) and c not in self.owned,'unallocated or overlapping cluster')
                        self.owned[c]=(i,a['ty'],a['name'],a['id'])
        req(len(self.owned)==sum(p.bit(self.vbits,i) for i in range(self.size)),'all allocated clusters uniquely owned')
        vi=p.one(self.records[3][1],0x70)['value'];req(vi[8:10]==bytes((3,1)) and p.u(vi,10,'H')==0,'clean NTFS 3.1')
        log=p.one(self.records[2][1],0x80);req(self.read_attr(log)==bytes([255])*log['size'],'blank native log')
    def file_group(self,i):
        off=(i//4)*P;at=self.map(self.ma,off)
        req(at%P==0 and self.map(self.ma,off+P-1)==at+P-1,'complete 4K FILE cohort mapping')
        lc=at//P;req(self.owned[lc][:3]==(0,0x80,''),'MFT DATA owner');return lc
    def fileref(self,i):return (p.u(self.records[i][0],16,'H')<<48)|i
    def dir_leaf(self,i):
        f,aa=self.records[i];req(p.u(f,22,'H')&3==3,'directory in use')
        rt=p.one(aa,0x90,'$I30')['value'];bm=p.one(aa,0xb0,'$I30')['value'];a=p.one(aa,0xa0,'$I30')
        req(p.u(rt,0,'I')==0x30 and p.u(rt,4,'I')==1 and p.u(rt,8,'I')==P and rt[28]==1,'index key/geometry')
        req(a['size']==a['init']==a['alloc']==P and bm==b'\x01'+bytes(7),'one allocated external index child')
        re=self.entries(rt,16,len(rt));req(len(re)==1 and re[0][0] is None and re[0][1]==0,'one root child')
        raw=self.read_attr(a);x=p.fix(raw,b'INDX');req(p.u(x,16,'Q')==0 and x[36]==0,'child VCN/leaf')
        rows=self.entries(x,24,len(x));req(all(child is None for val,child,off in rows),'single leaf')
        lc=self.map(a,0)//P;req(self.owned[lc]==(i,0xa0,'$I30',a['id']),'external leaf owner')
        return dict(lcn=lc,raw=raw,entries=[r[0] for r in rows if r[0] is not None])
    def lookup(self,d,name):
        leaf=self.dir_leaf(d);z=[v for v in leaf['entries'] if v[2].casefold()==name.casefold()]
        req(len(z)==1 and z[0][2]==name and z[0][1]==self.fileref(d),'root/leaf name binding')
        ref,parent,key=z[0];i=ref&((1<<48)-1);req(ref==self.fileref(i),'sequence binding')
        return i,leaf
    def target(self,label):
        parent,root=self.lookup(5,'cohort-'+label)
        n,leaf=self.lookup(parent,'zz-target-'+label+'.bin')
        f,aa=self.records[n];req(p.u(f,22,'H')==1 and p.u(f,18,'H')==1,'one regular hardlink')
        req(sorted((a['ty'],a['name'])for a in aa)==[(0x10,''),(0x30,''),(0x50,''),(0x80,'')],'bounded target attrs')
        fn=p.one(aa,0x30)['value'];req(p.u(fn,0,'Q')==self.fileref(parent) and fn[66:].decode('utf-16le')=='zz-target-'+label+'.bin','FILE_NAME identity')
        a=p.one(aa,0x80);req(a['non'] and a['init']==a['size']==a['alloc']==SIZE and a['flags']==a['cu']==0,'fully initialized fixed target')
        data=setruns(a);req(len(data)==SIZE//P and all(self.owned[c]==(n,0x80,'',a['id']) for c in data),'exact DATA ownership')
        meta={self.file_group(n),leaf['lcn']}
        req(len(meta)==2 and not meta&data,'distinct FILE and INDX and DATA')
        # Proposed per-target structural read scope only, not a versioned
        # multi-target Standard grant. Global known no-namespace-change
        # dependencies and shared root/parent FILE groups remain checked.
        common={0,self.file_group(0),self.file_group(5),self.file_group(6),self.file_group(10),self.mirr,root['lcn']}
        for z in (self.mb,self.va,p.one(self.records[10][1],0x80)):common|=setruns(z)
        rd=common|{self.file_group(parent)}|meta
        return dict(ino=n,seq=p.u(f,16,'H'),parent=parent,parent_seq=p.u(self.records[parent][0],16,'H'),
                    file_group=self.file_group(n),parent_group=self.file_group(parent),leaf=leaf['lcn'],data_runs=a['runs'],bytes=a['size'],
                    data=data,metadata_writes=meta,reads=rd,raw=a,leaf_raw=leaf['raw'],root_leaf=root['lcn'])
def tcmd(tools,env,*args):
    c=subprocess.run([str(tools/args[0]),*map(str,args[1:])],env=env,capture_output=True)
    req(c.returncode==0,c.stderr.decode(errors='replace'));return c.stdout
def actual_oracle(img,v,t,label,tools,env,payload):
    name=f'/cohort-{label}/zz-target-{label}.bin'
    listing=tcmd(tools,env,'ntfsls','-a','-i','-l','-p',f'/cohort-{label}',img).decode()
    req(re.search(r'^\s*'+str(t['ino'])+r'\s+16777216\s+.*zz-target-'+label+r'\.bin$',listing,re.M),'native lookup target')
    info=tcmd(tools,env,'ntfsinfo','-t','-F',name,img).decode()
    req(f'Dumping Inode {t["ino"]}' in info and 'Number of Hard Links:\t 1' in info and 'MFT Record Seq. Numb.:\t '+str(t['seq']) in info and all(re.search(k+r':\s*16777216 \(0x1000000\)',info,re.I) for k in ('Data size','Initialized size','Allocated size')),'native target attributes')
    r=tcmd(tools,env,'ntfscluster','-F',name,img).decode()
    for vcn,l,n in t['data_runs']:req(re.search(r'^\s*'+str(vcn)+r'\s+'+str(l)+r'\s+'+str(n)+r'\s*$',r,re.M),'native DATA runs')
    d=tcmd(tools,env,'ntfscluster','-F',f'/cohort-{label}',img).decode();req(re.search(r'^\s*0\s+'+str(t['leaf'])+r'\s+1\s*$',d,re.M),'native index run')
    req(tcmd(tools,env,'ntfscat',img,name)==payload==v.read_attr(t['raw']),'native exact DATA')
    req(tcmd(tools,env,'ntfscat','-a','0xa0','-n','$I30','-i',t['parent'],img)==p.fix(t['leaf_raw'],b'INDX'),'native exact USA-decoded I30')
    return True
def summarize(v,targets):
    a,b=targets;wa=a['metadata_writes']|a['data'];wb=b['metadata_writes']|b['data']
    cross=dict(write_write=sorted(wa&wb),A_write_B_read=sorted(wa&b['reads']),B_write_A_read=sorted(wb&a['reads']))
    # Guard primary + mirror shared mount lifetime, not per-target mutation.
    guard={v.file_group(3),v.mirr};req(not guard&(wa|wb),'guard shares target output')
    def tidy(t):
        return {k:x for k,x in t.items() if k not in ('data','raw','leaf_raw','metadata_writes','reads')}|dict(data_clusters=len(t['data']),metadata_writes=sorted(t['metadata_writes']),read_groups=sorted(t['reads']))
    return dict(mft_records=v.nrec,allocated_records=len(v.records),owned_clusters=len(v.owned),volume_clusters=v.size,
                targets=list(map(tidy,targets)),cross=cross,guard_lcns=sorted(guard),disjoint=not any(cross.values()),projected_scope_pages_per_target=[len(t['reads']) for t in targets],projected_scope_union_pages=len(a['reads']|b['reads']),projected_scope_shared_pages=len(a['reads']&b['reads']),native_independent_oracle=True)
def main():
    q=argparse.ArgumentParser();q.add_argument('--tools',type=Path,required=True);q.add_argument('--lib',type=Path,required=True);q.add_argument('--include',type=Path,required=True);a=q.parse_args()
    tools=a.tools.resolve();lib=a.lib.resolve();inc=a.include.resolve();env=os.environ.copy();env['LD_LIBRARY_PATH']=str(lib)
    req('2026.11.30' in tcmd(tools,env,'mkntfs','--version').decode(),'pinned ntfsprogs version')
    with tempfile.TemporaryDirectory() as td:
        d=Path(td);exe=d/'make_dirs';subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-I'+str(inc),'-L'+str(lib),'-o',str(exe),str(H/'make_dirs.c'),'-lntfs-3g'],check=True)
        pa=bytes((i*37+3)%251 for i in range(P))*4096;pb=bytes((i*19+5)%253 for i in range(P))*4096
        (d/'a.bin').write_bytes(pa);(d/'b.bin').write_bytes(pb);results={}
        for mode in ('interleaved','parents-first'):
            img=d/(mode+'.ntfs')
            with img.open('xb') as f:f.truncate(128*1024*1024)
            req(img.is_file() and not img.is_symlink() and img.stat().st_nlink==1 and img.stat().st_size==128*1024*1024,'only generated regular file')
            tcmd(tools,env,'mkntfs','-F','-Q','-T','-c4096','-s512','-L','ROAD-2TARGET',img)
            subprocess.run([str(exe),str(img),mode],env=env,check=True)
            tcmd(tools,env,'ntfscp',img,d/'a.bin','/cohort-A/zz-target-A.bin')
            tcmd(tools,env,'ntfscp',img,d/'b.bin','/cohort-B/zz-target-B.bin')
            v=Volume(img.read_bytes());ts=[v.target(l) for l in ('A','B')]
            for t,l,payload in zip(ts,('A','B'),(pa,pb)):req(actual_oracle(img,v,t,l,tools,env,payload),'native tool oracle')
            req(tcmd(tools,env,'ntfscat','-a','0xb0','-i','0',img)==v.mbits and tcmd(tools,env,'ntfscat','-a','0x80','-i','6',img)==v.vbits,'exact independent bitmaps')
            s=summarize(v,ts);req(s['disjoint']==(mode=='parents-first'),'constructive target/parent placement expected')
            if mode=='interleaved':req(s['cross']['A_write_B_read']==[ts[0]['file_group']]==[ts[1]['parent_group']],'actual interleaved layout read/write collision')
            results[mode]=s
    print(json.dumps(dict(scope='actual generated file allocation and disjoint physical footprint feasibility only; no Standard multi-target grant, runtime mount or benchmark',results=results),indent=2,sort_keys=True))
if __name__=='__main__':main()
