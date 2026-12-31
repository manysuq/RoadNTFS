#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Measurement-only exact single-read phase profile; native comparators unchanged."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-read-profile'
p=P/'read_compare.py';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='ca87afdcdd695fb7ed42a799504a44f1cae7bbc0afa0c3ef680b1f7332bae3bf'
t=raw.decode()
c=(P/'read_guest.c').read_bytes()
assert hashlib.sha256(c).hexdigest()=='0d169ce5fd97548ce3c59f9c2000042f88730dbdacc50b72d79a7e0607d8b2d5'
src=c.decode()
def csub(a,b):
    global src
    assert src.count(a)==1,(a[:120],src.count(a));src=src.replace(a,b)
def sub(a,b):
    global t
    assert t.count(a)==1,(a[:120],t.count(a));t=t.replace(a,b)
csub('if(stock){module("/nls_utf8.ko","");module("/ntfs3.ko","");}',
     'int new_ntfs=access("/ntfs.ko",F_OK)==0; if(stock){module("/nls_utf8.ko","");module(new_ntfs?"/ntfs.ko":"/ntfs3.ko","");}')
csub('stock?"ntfs3":"rntfsstdlab"','stock?(new_ntfs?"ntfs":"ntfs3"):"rntfsstdlab"')
csub('standard_normal_contract_fast=1 standard_cold_wave=1");','standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_single_read_phase=1");')
csub('"STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE "};','"STANDARD_FAST_SUMMARY ","COLD_MFT_CAPTURE ","STANDARD_LARGE_FOLIO ","STANDARD_LARGE_READ_WAVE ","STANDARD_LARGE_SINGLE_READ ","STANDARD_SINGLE_PHASE ","STANDARD_VALIDATION ","STANDARD_CONTROL "};')
sub("(H/'read_guest.c').read_text()","src")
sub("with tempfile.TemporaryDirectory(prefix='rntfs-read-equal-')as tmp:",
    "new_native_modules=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs/ntfs.ko.zst')]\nwith tempfile.TemporaryDirectory(prefix='rntfs-read-equal-')as tmp:")
sub("order=['road','ntfs3']\n        if (trial+(density=='dense')+(workload=='random'))%2:order.reverse()",
    "order=['road','ntfs3','ntfs'];rot=(trial+(density=='dense')+(workload=='random'))%len(order);order=order[rot:]+order[:rot]")
sub("entries+=native_modules if mode=='ntfs3'else","entries+=new_native_modules if mode=='ntfs'else native_modules if mode=='ntfs3'else")
sub("ko if mode=='road'else native_modules[-1][2]","ko if mode=='road'else new_native_modules[-1][2] if mode=='ntfs'else native_modules[-1][2]")
sub("row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))",
    """row.update(standard=su,session=sv,cold_capture=fields(log,'COLD_MFT_CAPTURE'))
                q=fields(log,'STANDARD_LARGE_FOLIO');g=fields(log,'STANDARD_LARGE_READ_WAVE');one=fields(log,'STANDARD_LARGE_SINGLE_READ')
                assert q['pages']==16 and q['begins']==q['wb_blocks']==q['dirty']==0,q
                assert g['fail']==g['fallback']==0 and g['waves']==g['drained'],g
                assert one['mode']==2 and one['fail']==one['fallback']==0,one
                if workload=='seq':assert su['fill_reads']==g['pages']==4096 and g['waves']==32 and g['bios']==34 and one['direct']==0,g
                else:assert su['fill_reads']==one['direct']==one['bypass']==256 and g['waves']==0,one
                ph=fields(log,'STANDARD_SINGLE_PHASE');want=256 if workload=='random'else 0
                assert all(ph[k]==want for k in ('calls','preflights','allocs','prepared','submits')),ph
                assert ph['total_ns']==sum(ph[k]for k in ('lock_ns','preflight_ns','alloc_ns','prepare_ns','submit_ns','post_ns','cleanup_ns')),ph
                assert ph['max_alloc_ns']<=ph['alloc_ns'] and ph['max_submit_ns']<=ph['submit_ns'],ph
                if want:assert all(ph[k]>0 for k in ('total_ns','alloc_ns','submit_ns')),ph
                else:assert not any(ph.values()),ph
                vd=fields(log,'STANDARD_VALIDATION');ctl=fields(log,'STANDARD_CONTROL')
                assert vd['log_batch']==1 and vd['log_pages']>0 and vd['log_batches']>0 and vd['log_ns']>0,vd
                row.update(large=q,grouped=g,single=one,single_phase=ph,validation=vd,control=ctl)""")
sub("'READ_COMPARE_ROW '","'SINGLE_PHASE_ROW '")
sub("'READ_COMPARE_PASS'","'SINGLE_PHASE_PASS'")
exec(compile(t,str(p),'exec'),globals())
