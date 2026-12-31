#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same-stage grouped16 vs single-request bypass vs direct demand read."""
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
opts='standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1'
csub('random=access("/random",F_OK)==0;','random=access("/random",F_OK)==0,old=access("/oldwave",F_OK)==0,single=access("/bypass16",F_OK)==0||access("/direct16",F_OK)==0,group=single||access("/group4",F_OK)==0||access("/group16",F_OK)==0;')
csub('else module("/rust_ntfs.ko","'+opts+'");',
     'else module("/rust_ntfs.ko",old?"'+opts+' standard_read_wave=1 standard_read_window_pages=128":'
     'access("/ungroup4",F_OK)==0?"'+opts+' standard_direct_folio=1 standard_large_folio_pages=4":'
     'access("/ungroup16",F_OK)==0?"'+opts+' standard_direct_folio=1 standard_large_folio_pages=16":'
     'access("/group4",F_OK)==0?"'+opts+' standard_direct_folio=1 standard_large_folio_pages=4 standard_large_grouped_read=1":'
     'access("/bypass16",F_OK)==0?"'+opts+' standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=1":'
     'access("/direct16",F_OK)==0?"'+opts+' standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2":'
     '"'+opts+' standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1");')
csub('"STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};','"STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","STANDARD_READ_WAVE ","STANDARD_READ_WINDOW ","STANDARD_LARGE_FOLIO ","STANDARD_LARGE_READ_WAVE ","STANDARD_LARGE_SINGLE_READ "};')
csub('char *p=strstr(msgs,tags[i]);ck(p!=NULL,"summary");',
     'if((i==3||i==4)&&!old){continue;}if(i==5&&old){continue;}if(i==6&&!group){continue;}if(i==7&&!single){continue;}char *p=strstr(msgs,tags[i]);ck(p!=NULL,"summary");')
def sub(a,b):
    global t
    assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub("(H/'read_guest.c').read_text()","src")
sub("a.add_argument('--trials',type=int,default=3);a=a.parse_args()",
    "a.add_argument('--baseline',type=Path,required=True);a.add_argument('--mode',choices=['oldwave','ungroup4','ungroup16','group4','group16','bypass16','direct16'],nargs='+',default=['oldwave','group16','bypass16','direct16']);a.add_argument('--trials',type=int,default=2);a=a.parse_args()")
sub("k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();",
    "k=Path(os.environ['RK_SWAP_MODULES']);assert a.baseline.is_file()and not a.baseline.is_symlink();ko=a.module.read_bytes();base=a.baseline.read_bytes();")
sub("order=['road','ntfs3']\n        if (trial+(density=='dense')+(workload=='random'))%2:order.reverse()",
    "order=list(a.mode);rot=(trial+(density=='dense')+(workload=='random'))%len(order);order=order[rot:]+order[:rot]")
sub("            if workload=='random':entries.append(('random',0o100400,b'1',0,0))",
    "            if workload=='random':entries.append(('random',0o100400,b'1',0,0))\n            entries.append((mode,0o100400,b'1',0,0))")
sub("entries+=native_modules if mode=='ntfs3'else [('rust_ntfs.ko',0o100400,ko,0,0)", "entries+=[('rust_ntfs.ko',0o100400,base if mode=='oldwave'else ko,0,0)")
sub("if mode=='road':assert ph","assert ph")
sub("ko if mode=='road'else native_modules[-1][2]","base if mode=='oldwave'else ko")
sub("            if mode=='road':","            if mode in a.mode:")
sub("row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))",
    """row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))
                assert phases[0]['read_sectors']==su['fill_reads']*8 and phases[1]['read_sectors']==0,phases
                if workload=='seq':assert su['fill_reads']==4096,su
                if mode=='oldwave':
                    wa=fields(log,'STANDARD_READ_WAVE')
                    assert wa['submitted']==wa['drained'] and wa['fail']==0 and wa['attempts']==wa['submitted']+wa['fallback'],wa
                    if workload=='seq':assert wa['pages']==4096 and wa['max']==128,wa
                    row['wave']=wa
                else:
                    q=fields(log,'STANDARD_LARGE_FOLIO')
                    assert q['pages']==int(mode[-2:]) if mode.endswith('16') else q['pages']==4,q
                    assert not any(q[k]for k in ('begins','large_begins','max','wb_owners','wb_blocks','partial_owners','dirty')),q
                    if workload=='seq':assert q['read_large']>0 and q['bio_blocks']>0,q
                    row['large']=q
                    if mode in ('group4','group16','bypass16','direct16'):
                        g=fields(log,'STANDARD_LARGE_READ_WAVE')
                        assert g['waves']==g['drained'] and g['fail']==g['failed_waves']==g['failed_pages']==g['failed_owners']==g['failed_bios']==0,g
                        assert g['pages']<=su['fill_reads'] and g['max']<=128,g
                        if workload=='seq':assert g['waves']>0 and g['pages']>0 and g['owners']<g['pages'] and g['max']==128,g
                        row['grouped']=g
                        if mode in ('bypass16','direct16'):
                            one=fields(log,'STANDARD_LARGE_SINGLE_READ');direct=mode=='direct16'
                            assert one['mode']==1+int(direct) and one['fail']==one['fallback']==0 and one['requested']==one['direct'],one
                            if workload=='random':assert one['bypass']==256 and one['direct']==256*int(direct) and g['fallback']==0 and g['waves']==0,one
                            row['single']=one
                        else:assert 'STANDARD_LARGE_SINGLE_READ' not in log
                    else:assert 'STANDARD_LARGE_READ_WAVE' not in log""")
sub("'READ_COMPARE_ROW '","'LARGE_SINGLE_READ_ROW '")
sub("'READ_COMPARE_PASS'","'LARGE_SINGLE_READ_PASS'")
exec(compile(t,str(p),'exec'),globals())
