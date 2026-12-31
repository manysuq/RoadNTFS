#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""No-write large-folio read qualification before testing its writer."""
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
csub('else module("/rust_ntfs.ko","'+opts+'");',
     'else module("/rust_ntfs.ko",access("/four",F_OK)==0?"'+opts+' standard_direct_folio=1 standard_large_folio_pages=4":"'+opts+' standard_direct_folio=1 standard_large_folio_pages=16");')
csub('"STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};','"STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","STANDARD_LARGE_FOLIO "};')
def sub(a,b):
    global t
    assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
sub("(H/'read_guest.c').read_text()","src")
sub("a.add_argument('--trials',type=int,default=3);a=a.parse_args()","a.add_argument('--pages',type=int,choices=[4,16],default=16);a.add_argument('--trials',type=int,default=1);a=a.parse_args()")
sub("order=['road','ntfs3']","order=['road']")
sub("            if workload=='random':entries.append(('random',0o100400,b'1',0,0))",
    "            if workload=='random':entries.append(('random',0o100400,b'1',0,0))\n            if a.pages==4:entries.append(('four',0o100400,b'1',0,0))")
sub("row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))",
    """row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))
                q=fields(log,'STANDARD_LARGE_FOLIO')
                assert q['pages']==a.pages and not any(q[k]for k in ('begins','large_begins','max','wb_owners','wb_blocks','partial_owners','dirty')),q
                assert phases[0]['read_sectors']==su['fill_reads']*8 and phases[1]['read_sectors']==0,phases
                if workload=='seq':assert su['fill_reads']==4096 and q['read_large']>0 and q['bio_blocks']>0,q
                row['large']=q""")
sub("'READ_COMPARE_ROW '","'LARGE_FOLIO_READ_ROW '")
sub("'READ_COMPARE_PASS'","'LARGE_FOLIO_READ_PASS'")
exec(compile(t,str(p),'exec'),globals())
