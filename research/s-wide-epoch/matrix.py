#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""One guest program, four variants, identical native synthetic seed per profile."""
from pathlib import Path
import tempfile,hashlib,os,re,fcntl,json,subprocess as sp,sys
import wide
import stamped_stream as st
fw=st.fw;rg=fw.rg;nt=fw.nt;B=4096
FLAGS='experimental_redo_epoch,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_packed,experimental_redo_buffered,experimental_redo_buffered_arena'
from common_matrix import allocation
def logical(original,spare,origins,width):
    N=len(original)//B;K=len(spare)//B
    tids=list(range(N));qids=list(range(N,N+K))
    target=bytearray(original);other=bytearray(spare)
    for x in range(0,N,width):
        n=min(width,N-x);end=x+n
        other[:n*B]=target[x*B:end*B];tids[x:end],qids[:n]=qids[:n],tids[x:end]
        for j in range(x,end):
            e,k=divmod(j,32)
            p=bytes((e*61+k*37+i*11)&255 for i in range(256))
            target[j*B:(j+1)*B]=p*16
    lcn=st.flatten(origins[0])+st.flatten(origins[1])
    return bytes(target),bytes(other),[st.compact([lcn[i]for i in ids])for ids in (tids,qids)]
def main(smod,fmod,smoke=False,clean_smoke=False,profile=False,wave=False,ordinary_wave=False,shape=1,split=True,restore_compare=False,borrow_compare=False):
    assert __debug__ and os.geteuid()!=0
    assert all(x.is_file()and not x.is_symlink()for x in ((smod,)if ordinary_wave else (smod,fmod)))
    k=Path(os.environ['RK_SWAP_MODULES']);v,res=rg.payload();res=res[:2048*B]
    assert len(v[0])==16*1024*1024 and len(res)==8*1024*1024
    with tempfile.TemporaryDirectory(prefix='rntfs-wide-s-normal-')as tmp:
        z=Path(tmp);t=z/'media';t.mkdir();f=wide.prep(t,split,v,res,shape,comparison_arena=True);img=f['image']
        original=img.read_bytes();pin=f['regpin'];before=st.native_records(original,f['ids'])
        arena=allocation(img,'.rustntfs-standby');assert arena['size']==4120*B
        bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        bystanders={name:nt.cli('ntfscat',str(img),'/'+name) for name in
                    ('fragment-anchor-A','fragment-anchor-B','fragment-anchor-C','alias-probe.bin')} if ordinary_wave else {}
        body=(fw.D/'common_write.c').read_text()
        assert body.count('step=narrow?1:8')==1
        body=body.replace('step=narrow?1:8','step=access("/per_mib",F_OK)==0?8:128')
        body=body.replace('#include <sys/stat.h>','#include <sys/stat.h>\n#include <sys/klog.h>\nstatic char msgs[1<<20];')
        body=body.replace('mode?"wal_pipeline=1":"typed_delay_ms=60000"','mode?"wal_pipeline=1":access("/wave",F_OK)==0?"typed_delay_ms=60000 s_window_pages=2048 extent_submit=1":access("/wide",F_OK)==0?"typed_delay_ms=60000 s_window_pages=2048":"typed_delay_ms=60000 s_window_pages=256"')
        if restore_compare:
            body=body.replace('access("/wave",F_OK)==0?"typed_delay_ms=60000 s_window_pages=2048 extent_submit=1"',
                              'access("/restore",F_OK)==0?"typed_delay_ms=60000 s_window_pages=2048 extent_submit=1 restore_wave=1":access("/wave",F_OK)==0?"typed_delay_ms=60000 s_window_pages=2048 extent_submit=1"')
        if borrow_compare:
            body=body.replace('access("/wave",F_OK)==0?"typed_delay_ms=60000 s_window_pages=2048 extent_submit=1"',
                              'access("/borrow",F_OK)==0?"typed_delay_ms=60000 s_window_pages=2048 extent_submit=1 borrow_folios=1":access("/wave",F_OK)==0?"typed_delay_ms=60000 s_window_pages=2048 extent_submit=1"')
        idx=body.rindex(' stop(1);return 0;')
        body=body[:idx]+''' if(!stock&&!mode){int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"log");msgs[nr]=0;char *str=msgs;
  while((str=strstr(str,"RANGE_DATA pages="))!=NULL){unsigned n=0;ck(sscanf(str,"RANGE_DATA pages=%u",&n)==1,"actual selected size");printf("WB %u\\n",n);str++;}
 }
'''+body[idx:]
        if restore_compare:
            body=body.replace('char *str=msgs;', 'char *str=msgs;int rw=strstr(msgs,"SUPER_CRC_WAVE pages=4096")!=NULL;ck(rw==(access("/restore",F_OK)==0),"exact checksum wave selection");printf("RESTORE_WAVE %d\\n",rw);')
        if borrow_compare:
            body=body.replace('char *str=msgs;', 'char *str=msgs;char *src=strstr(msgs,"S_SOURCE borrowed=");int borrow=0;size_t stage=0;ck(src&&sscanf(src,"S_SOURCE borrowed=%d stage_bytes=%zu",&borrow,&stage)==2&&borrow==(access("/borrow",F_OK)==0)&&stage==(borrow?0:8*1024*1024),"actual staging");printf("S_STAGE %zu\\n",stage);')
        if profile:
            body=body.replace('static char msgs[1<<20];','static char msgs[1<<20];\nstatic uint64_t cpuns(void){struct timespec t;ck(!clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&t),"cpu");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}')
            body=body.replace('unsigned nsync=0;','unsigned nsync=0;uint64_t p_cpu=0,f_cpu=0,cpu0,open_cpu,end_cpu;')
            body=body.replace('struct io boot=used();uint64_t begin=ns();','struct io boot=used();uint64_t begin=ns();cpu0=cpuns();')
            body=body.replace('uint64_t start=ns();last=start;','uint64_t start=ns();open_cpu=cpuns()-cpu0;last=start;')
            body=body.replace('uint64_t a=ns();ck(pwrite','uint64_t a=ns();cpu0=cpuns();ck(pwrite').replace('pw[e]=b-a;','pw[e]=b-a;p_cpu+=cpuns()-cpu0;')
            body=body.replace('if((e+1)%step==0){ck(!fsync','if((e+1)%step==0){cpu0=cpuns();ck(!fsync').replace('sy[nsync++]=last-b;','sy[nsync++]=last-b;f_cpu+=cpuns()-cpu0;')
            body=body.replace('ck(!close(f)&&!umount','cpu0=cpuns();ck(!close(f)&&!umount').replace('uint64_t end=ns();struct io z=used();','uint64_t end=ns();end_cpu=cpuns()-cpu0;struct io z=used();')
            body=body.replace(' printf("LIVE_SI',' printf("GUEST_CPU open=%llu pwrite=%llu fsync=%llu close=%llu\\n",(unsigned long long)open_cpu,(unsigned long long)p_cpu,(unsigned long long)f_cpu,(unsigned long long)end_cpu);\n printf("LIVE_SI')
            body=body.replace('char *str=msgs;', """char *str=msgs;while((str=strstr(str,"PHASE_ORDINARY epoch="))){char *end=strchr(str,'\\n');ck(end!=NULL,"phase");printf("OBS %.*s\\n",(int)(end-str),str);str=end+1;}
                 str=strstr(msgs,"EXTENT_IO_ORDINARY ");if(str){char *end=strchr(str,'\\n');ck(end!=NULL,"extent line");printf("OBS %.*s\\n",(int)(end-str),str);}
                 str=strstr(msgs,"S_RESIDUAL bh_calls=");ck(str!=NULL,"residual");char *end=strchr(str,'\\n');ck(end!=NULL,"residual line");printf("OBS %.*s\\n",(int)(end-str),str);str=msgs;""")
        guest=st.cc(z,'same_pid',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n#define GENERIC_FLAGS "'+FLAGS+'"\n'+body)
        stockfiles=[(Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
        s_ko=smod.read_bytes();f_ko=None if ordinary_wave else fmod.read_bytes()
        def rd(name,mode,markers=()):
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,guest,0,0)]
            if mode=='stock':entries+=stockfiles
            elif mode.startswith('S'):
                entries.extend([('rust_ntfs.ko',0o100400,s_ko,0,0),('roadntfs-test-pin',0o100400,pin,0,0)])
                if mode in ('S8','S8wave','S8read','S8borrow'):entries.append(('wide',0o100400,b'1',0,0))
                if mode in ('S8wave','S8read','S8borrow'):entries.append(('wave',0o100400,b'1',0,0))
                if mode=='S8read':entries.append(('restore',0o100400,b'1',0,0))
                if mode=='S8borrow':entries.append(('borrow',0o100400,b'1',0,0))
            else:entries.extend([('rust_ntfs.ko',0o100400,f_ko,0,0),('generic',0o100400,b'1',0,0)])
            for mark in markers:entries.append((mark,0o100400,b'1',0,0))
            dst=z/(name+'.gz');dst.write_bytes(rg.typed.newc(entries));return dst
        phys=allocation(img,'stream.bin'),allocation(img,'lab-reserved.bin')
        generic=None
        if not ordinary_wave:
            with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                fcntl.flock(lk,fcntl.LOCK_EX)
                rg.base.runvm(k,img,rd('rename','stock',['rename']));assert allocation(img,'.rustntfs-journal')==arena
                assert all(allocation(img,name)==start for name,start in zip(['stream.bin','lab-reserved.bin'],phys))
                rg.base.runvm(k,img,rd('activate','F',['initialise']));generic=img.read_bytes()
                assert allocation(img,'.rustntfs-journal')==arena and st.native_records(generic,f['ids'])==before
                assert nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
                for name,want in [('stream.bin',v[0]),('lab-reserved.bin',res)]:assert nt.cli('ntfscat',str(img),'/'+name)==want
        seedhash=[hashlib.sha256(q).hexdigest()for q in (original,generic)if q is not None]
        print('WIDE_SEED '+json.dumps(dict(sha256=seedhash,arena=arena,target=phys[0],reserve=phys[1],s_ko_sha256=hashlib.sha256(s_ko).hexdigest(),f_ko_sha256=hashlib.sha256(f_ko).hexdigest()if f_ko else None,fragment_profile=shape,split_native_groups=split)),flush=True)
        order=['S8wave','S8borrow','stock'] if borrow_compare else ['S8wave','S8read','stock'] if restore_compare else ['S8','S8wave','stock'] if ordinary_wave else ['S1','S8','S8wave','stock']if wave else ['S1','S8','stock']if profile else ['S1','S8'] if clean_smoke else ['S1','S8','F','stock'];rows=[]
        for per_mib in ((False,) if clean_smoke or profile or restore_compare else (False,True)):
            rounds=1 if smoke or clean_smoke or (per_mib and not ordinary_wave) else len(order)
            workload='fsync-per-MiB' if per_mib else 'fsync-once'
            roots={m:rd(m+str(per_mib),m,['per_mib']if per_mib else [])for m in order}
            goals={m:logical(v[0],res,f['origins'],256 if m=='S1'or per_mib else 2048)for m in ('S1','S8','S8wave','S8read','S8borrow')}
            target=goals['S1'][0];assert target==goals['S8'][0]
            with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                fcntl.flock(lk,fcntl.LOCK_EX)
                for trial in range(rounds):
                    for mode in order[trial:]+order[:trial]:
                        img.write_bytes(generic if mode=='F'else original);log=rg.base.runvm(k,img,roots[mode])
                        m=re.search(r'COMMON_RESULT ([^\r\n]+)',log);assert m
                        timing={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',m[1])}
                        fs=list(map(int,re.findall(r'(?m)^FS \d+ (\d+)',log)));pws=list(map(int,re.findall(r'(?m)^PW \d+ (\d+)',log)));assert len(fs)==(16 if per_mib else 1)and len(pws)==128
                        wb=list(map(int,re.findall(r'(?m)^WB (\d+)',log)))
                        width=256 if mode=='S1' or per_mib else 2048
                        assert wb==([width]*(4096//width) if mode.startswith('S')else []),(mode,workload,wb)
                        m=re.search(r'LIVE_SI (\d+) (\d+) (\d+) (\d+)',log);ls=list(map(int,m.groups()));times=(st.ticks(ls[:2]),st.ticks(ls[2:]))
                        raw=img.read_bytes();now=st.native_records(raw,f['ids'])
                        assert now[0][1][1:3]==times and all(a!=b for a,b in zip(times,before[0][1][1:3]))
                        assert now[0][1][0]==before[0][1][0] and now[0][1][3]==before[0][1][3] and now[1][1]==before[1][1]
                        expected_scratch=goals[mode][1] if mode.startswith('S')else res
                        assert [x[0]for x in now]==(goals[mode][2] if mode.startswith('S')else [x[0]for x in before])
                        for name,want in [('stream.bin',target),('lab-reserved.bin',expected_scratch),('$Bitmap',bitmap)]: assert nt.cli('ntfscat',str(img),'/'+name)==want
                        for name,data in bystanders.items():
                            assert nt.cli('ntfscat',str(img),'/'+name)==data
                        native_checked=False;road_clean=False
                        if trial==rounds-1 and mode!='stock':
                            readback=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text()
                            readback=readback.replace('#include <errno.h>','#include <errno.h>\n#include <stdint.h>')
                            readback=readback.replace('st.st_size==16777216&&','st.st_size>0&&').replace('for(int j=0;j<256;j++){','for(off_t j=0;j<st.st_size;j+=sizeof(a)){')
                            anchor='  check(!umount("/mnt"),"native readonly unmount");'
                            native_clock=f'  struct stat s;check(!stat("/mnt/stream.bin",&s)&&((uint64_t)s.st_mtim.tv_sec+11644473600ULL)*10000000ULL+s.st_mtim.tv_nsec/100=={times[0]}ULL&&((uint64_t)s.st_ctim.tv_sec+11644473600ULL)*10000000ULL+s.st_ctim.tv_nsec/100=={times[1]}ULL,"native clocks");\n'
                            assert readback.count(anchor)==1
                            native=st.cc(z,'stock-check',readback.replace(anchor,native_clock+anchor))
                            nr=rg.typed.native_init(z,k,native,[target,expected_scratch]);rg.base.runvm(k,img,nr,readonly=True);assert img.read_bytes()==raw
                            native_checked=True
                            if (clean_smoke and mode.startswith('S')) or (ordinary_wave and mode==('S8borrow'if borrow_compare else 'S8read'if restore_compare else 'S8wave')):
                                reader=readback.replace('  module("/nls_utf8.ko");module("/ntfs3.ko");','  module("/rust_ntfs.ko");')
                                reader=reader.replace('mount("/dev/vda","/mnt","ntfs3",MS_RDONLY|MS_NOSUID|MS_NODEV,"iocharset=utf8")','mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite")')
                                reader=reader.replace('same("/mnt/lab-reserved.bin","/scratch-expected");','')
                                reader=reader.replace(anchor,native_clock+anchor)
                                reader=reader.replace('SWAP_NTFS3_READONLY=','SWAP_GUEST=')
                                if mode=='S8read':
                                    reader=reader.replace('SYS_finit_module,fd,"",0','SYS_finit_module,fd,"restore_wave=1",0')
                                exe=st.cc(z,'clean-road',reader)
                                ent=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,s_ko,0,0),('roadntfs-test-pin',0o100400,pin,0,0),('target-expected',0o100444,target,0,0)]
                                rdclean=z/'clean-road.gz';rdclean.write_bytes(rg.typed.newc(ent))
                                rlog=rg.base.runvm(k,img,rdclean);assert 'SWAP_GUEST=PASS' in rlog and img.read_bytes()==raw
                                if mode=='S8read':assert 'SUPER_CRC_WAVE pages=4096' in rlog
                                road_clean=True
                                print('WIDE_CLEAN '+json.dumps(dict(mode=mode,fragment_profile=shape,split_native_groups=split,profile=workload,actual_epoch_pages=wb,bytes_unchanged=len(raw),native_clocks=times,raw_sha256=hashlib.sha256(raw).hexdigest())),flush=True)
                        rec=dict(profile=workload,driver=mode,trial=trial+1,fragment_profile=shape,split_native_groups=split,**timing,fsync_ns=fs,pwrite_ns=pws,decision_pages=wb,mtime_100ns=times[0],ctime_100ns=times[1],native_remount=native_checked,road_clean_remount=road_clean)
                        if borrow_compare and mode.startswith("S"):
                            r=re.search(r"^S_STAGE (\d+)",log,re.M);assert r and int(r[1])==(0 if mode=="S8borrow"else 8388608)
                            rec["private_staging_bytes"]=int(r[1])
                        if restore_compare and mode.startswith("S"):
                            r=re.search(r"^RESTORE_WAVE ([01])",log,re.M);assert r and int(r[1])==(mode=="S8read");rec["restore_wave"]=bool(int(r[1]))
                        if profile:
                            cpu=re.search(r'^GUEST_CPU ([^\r\n]+)',log,re.M);assert cpu
                            parse=lambda line:{key:int(val)for key,val in re.findall(r'(\w+)=(\d+)',line)}
                            rec['cpu_ns']=parse(cpu[1])
                            if mode.startswith('S'):
                                phases=[parse(x)for x in re.findall(r'^OBS PHASE_ORDINARY ([^\r\n]+)',log,re.M)]
                                residual=re.search(r'^OBS S_RESIDUAL ([^\r\n]+)',log,re.M)
                                assert residual and len(phases)==len(wb)
                                assert [x['pages']for x in phases]==wb
                                rec['phases']=phases;rec['residual']=parse(residual[1])
                                if mode=='S8wave':
                                    ew=re.search(r'^OBS EXTENT_IO_ORDINARY ([^\r\n]+)',log,re.M);assert ew
                                    rec['extent']=parse(ew[1])
                                    assert rec['extent']['batches']==2 and rec['extent']['blocks']==4096
                        rows.append(rec);print('WIDE_ROW ' +json.dumps(rec),flush=True)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True);p.add_argument('--f-module',type=Path);p.add_argument('--smoke',action='store_true');p.add_argument('--clean-smoke',action='store_true');p.add_argument('--profile',action='store_true');p.add_argument('--wave',action='store_true');p.add_argument('--ordinary-wave',action='store_true');p.add_argument('--fragment-profile',type=int,choices=(0,1),default=1);p.add_argument('--same-mft-group',action='store_true');p.add_argument('--restore-compare',action='store_true');p.add_argument('--borrow-compare',action='store_true');a=p.parse_args();assert not a.wave or a.profile
    assert not a.ordinary_wave or not (a.wave or a.profile or a.clean_smoke)
    assert a.ordinary_wave or a.f_module is not None
    assert not (a.restore_compare or a.borrow_compare) or a.ordinary_wave
    assert not (a.restore_compare and a.borrow_compare)
    main(a.s_module,a.f_module,a.smoke,a.clean_smoke,a.profile,a.wave,a.ordinary_wave,a.fragment_profile,not a.same_mft_group,a.restore_compare,a.borrow_compare)
