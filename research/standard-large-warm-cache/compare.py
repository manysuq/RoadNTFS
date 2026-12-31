#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Diagnostic: exact prefilled 16MiB file pagecache before identical fixed DATA writes."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-direct-folio'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2acdd9524f68b9839de32ef6714512a58259f889e1766e009c5cf328f1469a32'
extra=r"""
sub("sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B","sm,oracle,rg,nt,B=s.sm,s.oracle,s.rg,s.nt,s.B\nsys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))\nfrom chunk_native_console import attach as attach_native_console\nattach_native_console(rg.base)")
sub("choices=['coherent','direct'],nargs='+',default=['coherent','direct']",
    "choices=['base','large4','large16','wide4','wide16'],nargs='+',default=['base','large4','large16','wide4','wide16']")
sub('access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"',
    'access("/wide4",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=4 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1":access("/wide16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1":access("/large4",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=4 standard_large_grouped_read=1 standard_large_single_read=2":access("/large16",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2":access("/direct",F_OK)==0?"{opts} standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"')
sub("                    if mode=='direct':entries.append(('direct',0o100400,b'1',0,0))",
    "                    if mode=='base':entries.append(('direct',0o100400,b'1',0,0))\n                    if mode in ('large4','large16','wide4','wide16'):entries.append((mode,0o100400,b'1',0,0))")
assert t.count("if mode in ('coherent','direct'):")==2
t=t.replace("if mode in ('coherent','direct'):","if mode in ('base','large4','large16','wide4','wide16'):")
assert t.count("if mode=='direct':")==2
t=t.replace("if mode=='direct':","if mode!='ntfs3':")
assert t.count('"STANDARD_DIRECT_SUMMARY "};')==2
t=t.replace('"STANDARD_DIRECT_SUMMARY "};','"STANDARD_DIRECT_SUMMARY ","STANDARD_LARGE_FOLIO ","STANDARD_LARGE_READ_WAVE ","STANDARD_LARGE_SINGLE_READ ","STANDARD_WIDE_WINDOW "};')
sub('for(unsigned i=0;i<8;i++)','for(unsigned i=0;i<12;i++)')
sub('for(unsigned i=0;i<4;i++)','for(unsigned i=0;i<8;i++)')
sub("row['direct']=dv", '''row['direct']=dv
                                if mode!='base':
                                    q=fields(log,'STANDARD_LARGE_FOLIO');n=int(mode[4:] if mode.startswith('wide')else mode[5:])
                                    assert q['pages']==n and q['dirty']==0 and q['wb_blocks']==4096 and q['partial_owners']==0,q
                                    assert q['begins']==q['wb_owners'] and 4096//n<=q['begins']<=4096 and q['large_begins']>0 and 1<q['max']<=n,q
                                    assert q['read_large']>0 and q['read_pages']>0 and q['read_bios']==34 and q['bio_blocks']==4096 and q['scalar_blocks']==0,q
                                    row['large']=q
                                    g=fields(log,'STANDARD_LARGE_READ_WAVE');assert g['waves']==g['drained']==32 and g['pages']==4096 and g['max']==128 and g['fail']==g['fallback']==0,g
                                    one=fields(log,'STANDARD_LARGE_SINGLE_READ');assert one['mode']==2 and not any(v for k,v in one.items()if k!='mode'),one
                                    if mode.startswith('wide'):
                                        c=fields(log,'STANDARD_WIDE_WINDOW')
                                        assert c==dict(capacity=4096,extent=4096,gate=4096,max=32*a.fsync_group),c
                                        assert calls==groups and io['warm_flush']==calls,c
                                        row['wide']=c
                                    else:assert 'STANDARD_WIDE_WINDOW' not in log
                                else:assert 'STANDARD_LARGE_FOLIO' not in log''')
sub("row['reopen_direct']=dr", '''row['reopen_direct']=dr
                                if mode!='base':
                                    q=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_FOLIO');assert q['pages']==int(mode[4:] if mode.startswith('wide')else mode[5:]) and not any(v for k,v in q.items()if k!='pages'),q
                                    row['reopen_large']=q
                                    g=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_READ_WAVE');assert not any(g.values()),g
                                    one=fields(reopen_log,'REOPEN_SESSION STANDARD_LARGE_SINGLE_READ');assert one['mode']==2 and not any(v for k,v in one.items()if k!='mode'),one
                                    if mode.startswith('wide'):
                                        c=fields(reopen_log,'REOPEN_SESSION STANDARD_WIDE_WINDOW');assert c==dict(capacity=4096,extent=4096,gate=4096,max=0),c
                                        row['reopen_wide']=c
                                    else:assert 'REOPEN_SESSION STANDARD_WIDE_WINDOW' not in reopen_log
                                else:assert 'REOPEN_SESSION STANDARD_LARGE_FOLIO' not in reopen_log''')
sub("all(0<n<=2048 and 0<m<=128 for _,n,m in batches)","all(0<n<=(4096 if mode.startswith('wide')else 2048) and 0<m<=128 for _,n,m in batches)")
sub("assert calls>=2 if a.fsync_group==128 else calls>=groups","assert calls==groups if mode.startswith('wide')else (calls>=2 if a.fsync_group==128 else calls>=groups)")
sub("'DIRECT_DATA_ROW '","'WARM_CACHE_ROW '")
sub("'DIRECT_DATA_MATRIX_PASS rows='","'WARM_CACHE_PASS rows='")
sub("        prefix,source=attach((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0],source)",'        sub(\'#include <sys/stat.h>\',\'#include <sys/stat.h>\\n#include <linux/mman.h>\\nstatic unsigned char expected_old[16u<<20],warm_buf[128u*1024];\')\n        sub(\'struct timespec w={2000000000L,0};\',\'int oracle=open("/expected-old",O_RDONLY);ck(oracle>=0,"native old oracle");\\n size_t nold=0;while(nold<sizeof(expected_old)){ssize_t n=read(oracle,expected_old+nold,sizeof(expected_old)-nold);ck(n>0,"old oracle bytes");nold+=n;}\\n ck(!close(oracle),"close old oracle");\\n struct timespec w={2000000000L,0};\')\n        sub(\'struct io pre=used();uint64_t start=ns();last=start;\',\'struct io open_io=used();uint64_t open_done=ns(),open_cpu=cpu_ns();\\n uint64_t pt=ns(),pc=cpu_ns();\\n for(unsigned e=0;e<128;e++){\\n    ck(pread(f,warm_buf,sizeof(warm_buf),(off_t)e*sizeof(warm_buf))==(ssize_t)sizeof(warm_buf),"prefill exact bytes");\\n    ck(!memcmp(warm_buf,expected_old+(size_t)e*sizeof(warm_buf),sizeof(warm_buf)),"native old oracle");\\n }\\n struct cachestat_range cr={.off=0,.len=16u<<20};struct cachestat cstat={0};\\n ck(!syscall(SYS_cachestat,f,&cr,&cstat,0)&&cstat.nr_cache==4096&&cstat.nr_dirty==0&&cstat.nr_writeback==0,"all 4096 clean file-cache pages present");\\n uint64_t pe=ns(),pce=cpu_ns();struct io pi=used();\\n printf("PREFILL_RESULT ns=%llu cpu_ns=%llu read_sectors=%llu write_sectors=%llu flushes=%llu cache=%llu dirty=%llu writeback=%llu\\\\n",\\n  (unsigned long long)(pe-pt),(unsigned long long)(pce-pc),pi.rd-open_io.rd,pi.wr-open_io.wr,pi.fl-open_io.fl,\\n  (unsigned long long)cstat.nr_cache,(unsigned long long)cstat.nr_dirty,(unsigned long long)cstat.nr_writeback);\\n struct io pre=used();uint64_t start=ns();last=start;\')\n        sub(\'(unsigned long long)(start-begin)\',\'(unsigned long long)(open_done-begin)\')\n        sub(\'pre.rd-boot.rd,z.rd-pre.rd\',\'open_io.rd-boot.rd,z.rd-pre.rd\')\n        prefix,source=attach((rg.HERE/\'range_bench_init.c\').read_text().split(\'int main(void)\')[0],source)\n        sub(\'(unsigned long long)(cs-cb)\',\'(unsigned long long)(open_cpu-cb)\')\n        sub(\'pre.rdms-boot.rdms,pre.wrms-boot.wrms,pre.flms-boot.flms\',\'open_io.rdms-boot.rdms,open_io.wrms-boot.wrms,open_io.flms-boot.flms\')')
sub("                    entries+=native_modules if mode=='ntfs3'else","                    entries.append(('expected-old',0o100400,v,0,0))\n                    entries+=native_modules if mode=='ntfs3'else")
sub("                    io=fields(log,'MATCH_RESULT')","                    io=fields(log,'MATCH_RESULT')\n                    pf=fields(log,'PREFILL_RESULT');assert pf['cache']==4096 and pf['dirty']==pf['writeback']==pf['write_sectors']==pf['flushes']==0,pf")
sub('pwrite_ns=[j[1]for j in measured],fsync_ns=fs,**io)','pwrite_ns=[j[1]for j in measured],fsync_ns=fs,prefill=pf,**io)')
sub("counters['pages']==4096","counters['pages']==4096 and counters['fill_reads']==4096")
sub("        exe=sm.cc(z,'guest',prefix+'\\n'+source)",'        sub(\'uint64_t sy[C_MAX],pw[C_MAX],last,marks[C_MAX],cm[C_MAX];unsigned nsync=0;\',\'uint64_t sy[C_MAX],pw[C_MAX],last,marks[C_MAX],cm[C_MAX],pwc=0,fsc=0;unsigned nsync=0;\')\n        sub(\'uint64_t a=ns();ck(pwrite(f,in[e],width,pos)==width,"pwrite");uint64_t b=ns();pw[e]=b-a;\',\'uint64_t ca=cpu_ns(),a=ns();ck(pwrite(f,in[e],width,pos)==width,"pwrite");uint64_t b=ns(),cbp=cpu_ns();pw[e]=b-a;pwc+=cbp-ca;\')\n        sub(\'if((e+1)%step==0){uint64_t t=ns();ck(!fsync(f),"fsync");last=ns();sy[nsync++]=last-t;}\',\'if((e+1)%step==0){uint64_t fc=cpu_ns(),t=ns();ck(!fsync(f),"fsync");last=ns();fsc+=cpu_ns()-fc;sy[nsync++]=last-t;}\')\n        sub(\'for(unsigned e=0;e<calls;e++)printf("MATCH_PW\',\'printf("WARM_PHASE_CPU pwrite_ns=%llu fsync_ns=%llu\\\\n",(unsigned long long)pwc,(unsigned long long)fsc);\\n for(unsigned e=0;e<calls;e++)printf("MATCH_PW\')\n        exe=sm.cc(z,\'guest\',prefix+\'\\n\'+source)')
sub("prefill=pf,**io","prefill=pf,phase_cpu=fields(log,'WARM_PHASE_CPU'),**io")
"""
text=raw.decode()
anchor="\n'''\n# Execute original exact wrapper"
assert text.count(anchor)==1
exec(compile(text.replace(anchor,"\n"+extra.replace("'''",'"""')+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
