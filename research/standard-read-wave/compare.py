#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same-stage scalar/wave/stock matched no-write cold and warm file reads."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-read-profile'
p=P/'read_compare.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='ca87afdcdd695fb7ed42a799504a44f1cae7bbc0afa0c3ef680b1f7332bae3bf'
t=raw.decode()
c=(P/'read_guest.c').read_bytes()
assert hashlib.sha256(c).hexdigest()=='0d169ce5fd97548ce3c59f9c2000042f88730dbdacc50b72d79a7e0607d8b2d5'
src=c.decode()
def csub(a,b):
    global src
    assert src.count(a)==1,(a[:120],src.count(a));src=src.replace(a,b)
csub('random=access("/random",F_OK)==0;','random=access("/random",F_OK)==0,wave=access("/wave",F_OK)==0;')
opt='standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1'
csub('else module("/rust_ntfs.ko","'+opt+'");',
     'else module("/rust_ntfs.ko",wave?"'+opt+' standard_read_wave=1":"'+opt+'");')
csub('"STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};','"STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","STANDARD_READ_WAVE "};')
csub('char *p=strstr(msgs,tags[i]);ck(p!=NULL,"summary");','if(i==3&&!wave){continue;}char *p=strstr(msgs,tags[i]);ck(p!=NULL,"summary");')
def sub(a,b):
    global t
    assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub("(H/'read_guest.c').read_text()","src")
sub("a.add_argument('--trials',type=int,default=3);a=a.parse_args()",
    "a.add_argument('--mode',choices=['scalar','wave'],nargs='+',default=['scalar','wave']);a.add_argument('--trials',type=int,default=3);a=a.parse_args()")
sub("        order=['road','ntfs3']\n        if (trial+(density=='dense')+(workload=='random'))%2:order.reverse()",
    "        order=list(a.mode)+['ntfs3'];rotate=(trial+(density=='dense')+(workload=='random'))%len(order);order=order[rotate:]+order[:rotate]")
sub("            if workload=='random':entries.append(('random',0o100400,b'1',0,0))",
    "            if workload=='random':entries.append(('random',0o100400,b'1',0,0))\n            if mode=='wave':entries.append(('wave',0o100400,b'1',0,0))")
sub("if mode=='road':assert ph","if mode!='ntfs3':assert ph")
sub("ko if mode=='road'else","ko if mode!='ntfs3'else")
sub("            if mode=='road':","            if mode!='ntfs3':")
sub("                row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))",
    """                row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))
                if mode=='wave':
                    wa=fields(log,'STANDARD_READ_WAVE')
                    assert wa['submitted']==wa['drained'] and wa['attempts']==wa['submitted']+wa['fallback'] and wa['fail']==0,wa
                    assert wa['pages']+wa['scalar_pages']+wa['alloc_scalar_pages']+wa['single_pages']<=su['fill_reads'] and 0<=wa['max']<=32,wa
                    assert su['fill_reads']==(4096 if workload=='seq'else 256),su
                    assert phases[0]['read_sectors']==su['fill_reads']*8 and phases[1]['read_sectors']==0,phases
                    if workload=='seq':assert wa['submitted']>0 and wa['pages']>0 and wa['bios']>0,wa
                    row['wave']=wa
                else:assert 'STANDARD_READ_WAVE' not in log""")
sub("'READ_COMPARE_ROW '","'READ_WAVE_ROW '")
sub("'READ_COMPARE_PASS'","'READ_WAVE_PASS'")
exec(compile(t,str(p),'exec'),globals())
