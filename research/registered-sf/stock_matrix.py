#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Current canonical RTL5 versus distro ntfs3, exact matched ordinary images."""
from pathlib import Path
import tempfile,hashlib,os,re,fcntl,json,sys,subprocess as sp
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'s-separate-layout'))
import layout as gate
import layout_oracle as oracle
from geometry_positive import stock_init,cc
from stamped_stream import native_records
fw=gate.fw;rg=fw.rg;nt=fw.nt;B=4096
def sha(x):return hashlib.sha256(x).hexdigest()
def run(module,select,trials,cap_small=False,wave=False,pipeline=False,packing=False,entropy=False,layout_matrix=False):
    assert os.geteuid()!=0 and module.is_file()and not module.is_symlink() and trials>0
    k=Path(os.environ['RK_SWAP_MODULES']);vs,rs=rg.payload();ko=module.read_bytes();v=vs[0];r=rs[:2048*B]
    assert len(v)==4096*B
    stock=[(Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
    with tempfile.TemporaryDirectory(prefix='rntfs-private-current-matched-')as tmp:
        z=Path(tmp);native=stock_init(z);results=[]
        exe=cc(z,'matched-guest',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n'+Path(__file__).with_name('stock_cap_guest.c' if cap_small else 'stock_guest.c').read_text())
        for dense in (False,True):
            density='dense'if dense else 'sparse'
            if select and not select.startswith(density):continue
            t=z/density;t.mkdir();f=gate.prep(t,True,[v]*3,r,0,bystanders=1024 if dense else 0)
            img=f['image'];seed=img.read_bytes()
            idx=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[idx:idx+1024],512);records=nt.get(mr,nt.data(mr)[0]+48,'Q')//1024
            assert (records>=1024)==dense,(dense,records)
            before=native_records(seed,f['ids'])
            bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
            for workload,steps,width,step,offset in ([('pressure',64,4*B,1,0),('revisit',64,4*B,1,0)] if layout_matrix else [('small',64,4*B,1,61*B),('bulk-once',128,32*B,128,0),('bulk-mib',128,32*B,8,0)]):
                case=density+'-'+workload
                if select and select!=case:continue
                if cap_small and not layout_matrix and workload!='small':continue
                offsets=([B*(32+e*13)for e in range(64)]if workload=='pressure' else
                    [B*(61+4*e if e<16 else 320+13*(e-16)if e<40 else 61+4*(e-40)if e<56 else 900+13*(e-56))for e in range(64)]if workload=='revisit'else
                    [offset+e*width for e in range(steps)])
                jobs=[[(offsets[e],width)for e in range(g,g+step)]for g in range(0,steps,step)]
                truth_target=bytearray(v)
                for e in range(steps):
                    p=offsets[e]
                    truth_target[p:p+width]=oracle.payload(e+1,width,entropy)
                truth_target=bytes(truth_target)
                c=t/workload;c.mkdir();roots={}
                modes=(['pipe','pack','ntfs3'] if packing else ['road','wave','pipe','ntfs3'] if pipeline else ['road','wave','capacity','ntfs3'] if wave else ['road','capacity','ntfs3']) if cap_small else ['road','ntfs3']
                if layout_matrix:modes=['legacy','wide','adaptive','ntfs3']
                for mode in modes:
                    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
                    entries+=stock if mode=='ntfs3'else [('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
                    flag='small'if workload in ('small','pressure','revisit')else 'per_mib'if workload=='bulk-mib'else None
                    if flag:entries.append((flag,0o100400,b'1',0,0))
                    if layout_matrix:entries.append((workload,0o100400,b'1',0,0))
                    if mode in ('capacity','wave','pipe','pack','legacy','wide','adaptive'):entries.append((mode,0o100400,b'1',0,0))
                    if entropy:entries.append(('entropy',0o100400,b'1',0,0))
                    rd=c/(mode+'.gz');rd.write_bytes(rg.typed.newc(entries));roots[mode]=rd
                for trial in range(trials):
                    if cap_small:
                        rot=(trial+int(dense))%len(modes);order=modes[rot:]+modes[:rot]
                    else:
                        order=list(modes)
                        if (trial+int(dense)+(workload=='bulk-mib'))%2:order.reverse()
                    for mode in order:
                        d=c/(str(trial)+'-'+mode);d.mkdir();test=d/'normal.img';test.write_bytes(seed)
                        active=dict(f,image=test);assert test.read_bytes()==seed
                        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                            fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,test,roots[mode])
                            m=re.search(r'MATCH_RESULT ([^\r\n]+)',log);assert m
                            timing={key:int(value)for key,value in re.findall(r'(\w+)=(\d+)',m[1])}
                            rows=[tuple(map(int,x))for x in re.findall(r'MATCH_PW (\d+) (\d+) (\d+) (\d+)',log)]
                            fs=[tuple(map(int,x))for x in re.findall(r'MATCH_FS (\d+) (\d+)',log)]
                            assert [x[0]for x in rows]==list(range(steps))and [x[0]for x in fs]==list(range(len(jobs)))
                            stamps={x[0]+1:x[2]for x in rows};final=rows[-1][2:4]
                            raw=test.read_bytes();now=native_records(raw,f['ids'])
                            assert now[0][1][1:3]==final and all(list(now[0][1])[i]==before[0][1][i]for i in (0,3)) and now[1][1]==before[1][1]
                            routes=[];transport=[];expected_scratch=r;pipe_witness=None;packed_witness=[];slots=[];nruns=[];checkpoints=[]
                            if mode!='ntfs3':
                                assert all(x[2]==x[3]for x in rows)
                                expected,(want,expected_scratch),routes,checkpoints,homes,layouts=oracle.model(active,seed,[len(v),len(r)],jobs,stamps,1 if mode in ('capacity','legacy','wide','adaptive') else 2,4,True,one_mount=True,fixed_pipeline=mode in ('pipe','pack','legacy','wide','adaptive'),fixed_pack=mode=='pack',fixed_late=layout_matrix,entropy=entropy,packed_witness=packed_witness,s_layout={'wide':1,'adaptive':2}.get(mode,0),slot_witness=slots,native_run_witness=nruns)
                                assert want==truth_target
                                observed=[(int(e),m,int(first),int(pages),w)for e,m,first,pages,w in re.findall(r'MATCH_ROUTE JOINT_ROUTE epoch=(\d+) ([SF]) first=(\d+) pages=(\d+) reason=([\w-]+)',log)]
                                assert observed==routes,(case,observed,routes)
                                transport=[tuple(map(int,x))for x in re.findall(r'MATCH_TRANSPORT F4_TRANSPORT wave=(\d+) payload_pages=(\d+) home_pages=(\d+) completion_groups=(\d+)',log)]
                                if wave or pipeline or packing or layout_matrix:
                                    batched=mode in ('wave','pipe','pack','legacy','wide','adaptive')
                                    assert transport==[(int(batched),stored,n,2 if batched else stored+n)for (_,raw,stored,used),n in zip(packed_witness,[r[3]for r in routes if r[1]=='F'])]
                                    assert len(packed_witness)==sum(r[1]=='F'for r in routes)
                                    if mode=='pack':
                                        assert all((used==0)==(stored==raw)for e,raw,stored,used in packed_witness)
                                        if entropy:assert all(not used for e,raw,stored,used in packed_witness)
                                        else:assert any(used for e,raw,stored,used in packed_witness)
                                pipe_witness=None
                                if mode in ('pipe','pack'):
                                    ack=[tuple(map(int,x))for x in re.findall(r'MATCH_PIPE F_PIPE_ACK epoch=(\d+) checkpoint=(\d+)',log)]
                                    assert ack==[(e,32*((e-1)//32))for e in range(1,65)],ack
                                    drains=[int(x)for x in re.findall(r'MATCH_PIPE F_PIPE_DRAIN epoch=(\d+)',log)]
                                    assert drains==checkpoints==[32,64],(drains,checkpoints)
                                    stable=[int(x)for x in re.findall(r'MATCH_PIPE F_PIPE_PRIOR_STABLE epoch=(\d+)',log)]
                                    assert stable==[e for e in range(1,64)if e!=32],stable
                                    pipe_witness=dict(ack=ack,drains=drains,prior_home_stable=stable)
                                    assert timing['cold_flush']==137,timing

                                if layout_matrix:
                                    assert mode in ('legacy','wide','adaptive')
                                    assert [int(e)for e in re.findall(r'MATCH_C SUPER_HOME epoch=(\d+)',log)]==checkpoints
                                    assert [(int(e),int(q))for e,q in re.findall(r'MATCH_SLOT S_INTERVAL epoch=(\d+) reserve=(\d+)',log)]==(slots if mode!='legacy'else [])
                                    path={e:m for e,m,_,_,_ in routes}
                                    ack=[tuple(map(int,x))for x in re.findall(r'MATCH_PIPE F_PIPE_ACK epoch=(\d+) checkpoint=(\d+)',log)]
                                    assert ack==[(e,max([0]+[c for c in checkpoints if c<e]))for e,m in path.items()if m=='F'],ack
                                    drains=[int(x)for x in re.findall(r'MATCH_PIPE F_PIPE_DRAIN epoch=(\d+)',log)]
                                    assert drains==[c for c in checkpoints if path[c]=='F']
                                    stable=[int(x)for x in re.findall(r'MATCH_PIPE F_PIPE_PRIOR_STABLE epoch=(\d+)',log)]
                                    assert stable==[e for e,m in path.items()if m=='F'and path.get(e+1)=='F'and e not in checkpoints],stable
                                    pipe_witness=dict(ack=ack,drains=drains,prior_home_stable=stable)
                                assert [x[3]for x in routes]==([4]*64 if workload in ('small','pressure','revisit')else [256]*16 if step==8 else [2048]*2)
                                if mode not in ('capacity','legacy','wide','adaptive'):assert all(x[1]==('F'if workload=='small'else 'S')for x in routes)
                                if raw!=expected:
                                    off=next(i for i,(l,r)in enumerate(zip(raw,expected))if l!=r)
                                    raise AssertionError(('physical expected',case,off,raw[off:off+16].hex(),expected[off:off+16].hex()))
                            else:
                                assert [x[0]for x in now]==[x[0]for x in before]
                                off=f['ranges'][2];assert raw[off:off+38*B]==seed[off:off+38*B]
                            for name,want in [('stream.bin',truth_target),('lab-reserved.bin',expected_scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(test),'/'+name)==want
                            stockrd=rg.typed.native_init(d,k,native,[truth_target,expected_scratch]);rg.base.runvm(k,test,stockrd,readonly=True);assert test.read_bytes()==raw
                        record=dict(case=case,mode=mode,trial=trial+1,order=order,mft_records=records,origin=f['origins'],seed_sha256=sha(seed),road_module_sha256=sha(ko),stock_module_sha256=sha(stock[-1][2]),guest_sha256=sha(exe),pwrite=steps,fsync=len(jobs),user_bytes=steps*width,route_pages=[x[3]for x in routes],route_modes=[x[1]for x in routes],routes=routes,native_runs=nruns,slot_witness=slots,checkpoints=checkpoints,transport=transport,pipeline=pipe_witness,packed=packed_witness,entropy=entropy,pwrite_ns=[x[1]for x in rows],fsync_ns=[x[1]for x in fs],**timing,final_si=final,native_logical_sha256=[sha(truth_target),sha(expected_scratch)],full_image_sha256=sha(raw),exact_image=mode!='ntfs3',stock_readonly=True)
                        results.append(record);print('CURRENT_ROW '+json.dumps(record),flush=True)
                        test.unlink()
        assert len(results)==(4*trials*(1 if select else 4) if layout_matrix else (4 if wave or pipeline else 3)*trials*(1 if select else 2) if cap_small else 2*trials*(1 if select else 6)),(select,len(results))
        print('CURRENT_MATCHED_ORDINARY_PASS',flush=True)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True);p.add_argument('--case',choices=[d+'-'+w for d in ('sparse','dense')for w in ('small','bulk-once','bulk-mib','pressure','revisit')]);p.add_argument('--trials',type=int,default=3);p.add_argument('--cap-small',action='store_true');p.add_argument('--wave',action='store_true');p.add_argument('--pipeline',action='store_true');p.add_argument('--packing',action='store_true');p.add_argument('--entropy',action='store_true');p.add_argument('--s-layout-matrix',action='store_true');a=p.parse_args();assert not(a.wave or a.pipeline or a.packing or a.entropy)or a.cap_small;assert sum((a.wave,a.pipeline,a.packing))<=1;assert not a.s_layout_matrix or a.cap_small and not(a.wave or a.pipeline or a.packing);assert not a.case or (a.case.endswith(('-pressure','-revisit')) if a.s_layout_matrix else a.case.endswith('-small') if a.cap_small else not a.case.endswith(('-pressure','-revisit')));run(a.s_module,a.case,a.trials,a.cap_small,a.wave,a.pipeline,a.packing,a.entropy,a.s_layout_matrix)
