#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual EIO injection in one scattered ordinary durable epoch on disposable QEMU."""
import argparse,hashlib,importlib.util,json,os,struct,subprocess,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
P=HERE.parent/'standard-pair-writeback'/'fault.py'
spec=importlib.util.spec_from_file_location('pair_fault',P)
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
writer,sm,pr,nt,B,R,a,rg=base.writer,base.sm,base.pr,base.nt,base.B,base.R,base.a,base.rg
WRITES=[(181,0x71),(32,0x83),(800,0x95),(413,0xa7)]
def guest(out,cold_policy=0,compiled_wave=False,typed_meta=False,owned_cohort=False,owned_shadow=False):
    s=(P.parent/'fault_guest.c').read_text()
    s=s.replace('"DIRECT_WAVE_SUMMARY ",','"DIRECT_SCATTER_SUMMARY ","registered extent DATA completion returned ","DIRECT_WAVE_SUMMARY ",')
    i=s.index(' module("/rust_ntfs.ko",');j=s.index('\n',i)
    s=s[:i]+' module("/rust_ntfs.ko",OPT " ordinary_bound_prepare=1 ordinary_raw_stamp=1 ordinary_scatter_epochs=1");'+s[j:]
    if compiled_wave:
        s=s.replace('ordinary_scatter_epochs=1"', 'ordinary_scatter_epochs=1 ordinary_compiled_stamp=1 ordinary_meta_wave=1"')
    if typed_meta:
        assert compiled_wave and not cold_policy
        s=s.replace('ordinary_meta_wave=1"','ordinary_meta_wave=1 ordinary_native_meta_txn=1"')
        s=s.replace('const char *tags[]={','const char *tags[]={"DIRECT_NATIVE_META_SUMMARY ","DIRECT_OWNED_COHORT_SUMMARY ",')
    if owned_cohort:
        assert typed_meta
        s=s.replace('ordinary_native_meta_txn=1"','ordinary_native_meta_txn=1 ordinary_owned_cohort=1"')
    if owned_shadow:
        assert owned_cohort
        s=s.replace('ordinary_owned_cohort=1"','ordinary_owned_cohort=1 ordinary_scope_shadow=1 direct_projection_shadow=1 direct_locator_shadow=1"')
    if cold_policy:
        assert cold_policy in (1,2)
        s=s.replace('ordinary_scatter_epochs=1"',f'ordinary_scatter_epochs=1 ordinary_cold_policy={cold_policy}"')
        s=s.replace('const char *tags[]={','const char *tags[]={"DIRECT_WRITER_MOUNT ",')
    old=' unsigned char data[4*B];memset(data,0x9d,sizeof(data));\n ck(pwrite(f,data,sizeof(data),61*B)==(ssize_t)sizeof(data),"initial data dirty");'
    assert s.count(old)==1
    s=s.replace(old,' unsigned char data[4*B];\n'+''.join(f' memset(data,{v},sizeof(data));ck(pwrite(f,data,sizeof(data),{pos}*B)==(ssize_t)sizeof(data),"scatter data dirty");\n'for pos,v in WRITES))
    p=out/'guest.c';p.write_text(s);exe=out/'pid1'
    subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',p,'-o',exe],check=True)
    return exe.read_bytes()
def main(args):
    typed_meta=getattr(args,'typed_meta',False)
    owned_cohort=getattr(args,'owned_cohort',False);owned_shadow=getattr(args,'owned_shadow',False)
    assert not owned_cohort or typed_meta
    assert not owned_shadow or owned_cohort
    assert not typed_meta or (args.compiled_wave and not args.cold_policy)
    assert not args.compiled_wave or (not args.cold_policy and set(args.faults)<={'data-first','data-last','file','indx','flush'}), 'existing isolated ordinary error fixtures only'
    assert os.geteuid()!=0 and args.module.is_file()and not args.module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);ko=args.module.read_bytes()
    vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
    truth=bytearray(v)
    for pos,val in WRITES:truth[pos*B:(pos+4)*B]=bytes([val])*(4*B)
    truth=bytes(truth);rows=[]
    with tempfile.TemporaryDirectory(prefix='rntfs-scatter-eio-')as tmp:
        z=Path(tmp);exe=guest(z,args.cold_policy,args.compiled_wave,typed_meta,owned_cohort,owned_shadow)
        for density in args.density:
            d=z/density;d.mkdir()
            f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            image=f['image'];seed=image.read_bytes();wire,_,_,_=writer.base.bundle(image,f['ids'])
            g=struct.unpack_from('<Q',seed,48)[0]*B;mirror=struct.unpack_from('<Q',seed,56)[0]*B
            assert seed[g:g+B]==seed[mirror:mirror+B]
            _,state,table,lcns,shape=pr.wrapped_inputs(seed,f['ids'])
            _,info=pr.one(*state,f['ids'][0],table,pr.TIMES[0]);assert info['node']>=0
            loc={'file':shape['target_group_lcn']*B,'indx':lcns[info['node']]*B}
            mft,_,_=pr.stream(seed,pr.decode(seed[g:g+R]),0x80)
            target=pr.decode(mft[f['ids'][0]*R:(f['ids'][0]+1)*R]);native_runs,_,_=pr.mapping(target,0x80)
            data={}
            for pos,val in sorted(WRITES):
                found=[(l+pos-vcn)*B for vcn,l,n in native_runs if vcn<=pos and pos+4<=vcn+n]
                assert len(found)==1
                data[pos]=found[0]
            assert all(x+4*B<=y or y+4*B<=x for i,x in enumerate(data.values()) for y in list(data.values())[:i])
            loc.update({'data-first':data[min(data)],'data-last':data[max(data)]})
            assert len({*loc.values(),g,mirror})==6
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),
                     ('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),
                     ('roadntfs-test-pin',0o100400,f['regpin'],0,0),('roadntfs-direct-pin',0o100400,hashlib.sha256(wire).digest(),0,0),
                     ('roadntfs-direct-seed',0o100400,wire,0,0),('roadntfs-direct-rw-lab',0o100400,b'DIRECT-NTFS-LAB1',0,0),
                     ('roadntfs-ordinary-contract',0o100400,b'ORDINARY-NTFS-L1',0,0)]
            rd=d/'fault.gz';rd.write_bytes(rg.typed.newc(entries))
            for mode in args.faults:
                w=d/mode;w.mkdir();im=w/'disk.img';im.write_bytes(seed);assert im.read_bytes()==seed
                log=base.runfault(k,im,rd,loc.get(mode),w)
                result=base.kv(log,'PAIR_FAULT_RESULT')
                assert result['first_errno']==result['second_errno']==result['next_write_errno']==5 and result['reopen_errno']==117
                ds=base.kv(log,'DIRECT_WRITER_SUMMARY');ss=base.kv(log,'STANDARD_SUMMARY')
                assert ds['rc']==-5 and ds['dirty']==1 and ds['guard_transitions']==1 and ds['checked_flushes']==1,ds
                assert ss['rc']==-5 and ss['batches']==ss['pages']==ss['members']==0 and ss['errors']>=1,ss
                gs=base.kv(log,'DIRECT_SCATTER_SUMMARY');assert gs['enabled']==1 and gs['max_pages']==gs['max_members']==0,gs
                data_failed=mode.startswith('data-')
                bs=None if typed_meta else writer.bound_oracle(log,1,True,False)
                raw_stamp=None if typed_meta else writer.raw_oracle(log,1,True,False)
                native=None;owned=None
                if typed_meta:
                    native=base.kv(log,'DIRECT_NATIVE_META_SUMMARY')
                    assert native['enabled']==1 and native['state']==3 and native['prepares']==2 and native['commits']==native['aborts']==1 and native['shadows']==(2 if owned_shadow else 0),native
                    if not owned_shadow:assert native['resident']==native['engine']<native['legacy'],native
                    if 'DIRECT_OWNED_COHORT_SUMMARY ' in log:
                        owned=base.kv(log,'DIRECT_OWNED_COHORT_SUMMARY')
                        assert owned['enabled']==int(owned_cohort) and owned['state']==3 and owned['token']==0 and owned['mutable_alias']==int(not owned_cohort),owned
                        if owned_cohort:
                            assert 0<owned['owner_bytes']<owned['copy_engine_bytes'],owned
                            assert owned['copy_prepares']==(2 if owned_shadow else 0) and owned['copy_commits']==(1 if owned_shadow else 0),owned
                            assert owned['shadow_checks']==((7 if data_failed else 8) if owned_shadow else 0) and owned['shadow_state']==(3 if owned_shadow else 0),owned
                    else:assert not owned_cohort
                ps=base.kv(log,'DIRECT_PAIR_SUMMARY')
                wave=None;compiled=None
                if args.compiled_wave:
                    writer.pair_oracle(log,0,True)
                    compiled=None if typed_meta else writer.compiled_oracle(log,1,True,False)
                    wave=base.kv(log,'DIRECT_WAVE_SUMMARY')
                    assert wave['enabled']==1 and wave['fallbacks']==0
                    if data_failed:
                        # Existing unchanged ordinary DATA completion failed;
                        # typed pending metadata must be aborted, not submitted.
                        assert wave['attempts']==wave['completed']==wave['errors']==wave['submits']==wave['waits']==0,wave
                        assert ds['metadata_pages']==2 and 'registered extent DATA completion returned -5' in log
                    else:
                        assert wave['attempts']==1 and wave['submits']==wave['waits']==2 and 'I/O error' in log
                        if mode=='flush':assert wave['completed']==1 and wave['errors']==0 and ds['metadata_pages']==4
                        else:assert wave['completed']==0 and wave['errors']==1 and ds['metadata_pages']==2
                elif data_failed:
                    writer.pair_oracle(log,0,True)
                    assert ds['metadata_pages']==2 and 'registered extent DATA completion returned -5' in log
                else:
                    assert ps['enabled']==ps['epochs']==1 and ps['waits']==2,ps
                    if mode=='flush':assert ps['completed']==1 and ps['errors']==0 and ds['metadata_pages']==4
                    else:assert ps['completed']==0 and ps['errors']==1 and ds['metadata_pages']==2
                admission=None
                if args.cold_policy:
                    cm=base.kv(log,'DIRECT_WRITER_MOUNT')
                    assert cm['cold_policy']==args.cold_policy and cm['cold_match']==1
                    admission={k:cm[k] for k in ('cold_policy','cold_match')}
                after,_=writer.model(seed,f['ids'],truth,[(result['mtime'],result['ctime'])])
                dirty=a.guard(seed[g:g+B],True);raw=im.read_bytes();expect=bytearray(after)
                expect[g:g+B]=expect[mirror:mirror+B]=dirty;outcomes={}
                for target in ('file','indx'):
                    at=loc[target];obs=raw[at:at+B]
                    if data_failed or mode==target:assert obs==seed[at:at+B],(target,'must remain old')
                    elif mode=='flush':assert obs==after[at:at+B],target
                    else:assert obs in (seed[at:at+B],after[at:at+B]),target
                    expect[at:at+B]=obs;outcomes[target]='old'if obs==seed[at:at+B]else'new'
                for pos,at in data.items():
                    obs=raw[at:at+4*B]
                    if data_failed and at==loc[mode]:assert obs==seed[at:at+4*B],(pos,'failed DATA span must remain old')
                    else:assert obs==after[at:at+4*B],(pos,'other DATA span must complete')
                    expect[at:at+4*B]=obs;outcomes[str(pos)]='old'if obs==seed[at:at+4*B]else'new'
                assert raw==bytes(expect),'unexpected raw bytes outside exact guarded scatter epoch'
                row=dict(case=density,fault=mode,locations=loc,data_positions=data,dirty_primary=g,dirty_mirror=mirror,result=result,
                    writer=ds,pair=ps,bound=bs,raw_stamp=raw_stamp,standard=ss,outcomes=outcomes,exact_raw=True,cold_admission=admission,compiled_wave=wave,compiled=compiled,native_meta=native,owned_cohort=owned,
                    module_sha256=writer.sha(ko),postimage_sha256=writer.sha(raw),guest_sha256=writer.sha(exe),cfg=(w/'fault.conf').read_text())
                rows.append(row);print('SCATTER_EIO_ROW '+json.dumps(row),flush=True)
                if args.output:args.output.write_text(json.dumps(rows,indent=2)+'\n')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense'])
    p.add_argument('--faults',nargs='+',choices=['data-first','data-last','file','indx','flush'],default=['data-first','data-last','file','indx','flush'])
    p.add_argument('--compiled-wave',action='store_true')
    p.add_argument('--typed-meta',action='store_true',help='same metadata fault, unified ordinary metadata transaction only')
    p.add_argument('--owned-cohort',action='store_true',help='same error fixture, unique const-leased cohort')
    p.add_argument('--owned-shadow',action='store_true',help='same error fixture, independent full copy shadow')
    p.add_argument('--cold-policy',type=int,choices=[0,1,2],default=0)
    p.add_argument('--output',type=Path);main(p.parse_args())
