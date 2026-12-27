#!/usr/bin/env python3
"""Read only a previously generated private compact-writer CLOSED fixture.
Never opens a device. Native FILE runs are decoded afresh from disk bytes,
not imported from the expected JSON table."""
from pathlib import Path
import hashlib,json,os,stat,subprocess as sp,shlex
import pool_write_gate as pg
def main():
 d=Path(os.environ['POOL_VIEW_DIR']);root=d/'native-clean.img';mf=d/'native-clean.json'
 for p in (root,mf):
    m=p.lstat().st_mode;assert stat.S_ISREG(m) and not(m&0o222)
 assert root.stat().st_size==128*1024**2 and mf.stat().st_size<=65536
 g=json.loads(mf.read_bytes());assert g['kind']=='CLOSED compact buffered S, actual RoadNTFS fsyncs and native HOME' and g['stock_ntfs3_read_only']
 H=lambda b:hashlib.sha256(b).hexdigest();raw=root.read_bytes();assert H(raw)==g['sha256'];nt=pg.rg.nt
 assert g['cluster_bytes']==4096 and g['record_bytes']==1024 and g['sector_bytes']==512
 m0=nt.get(raw,48,'Q')*4096;ml=nt.data(nt.rec_decode(raw[m0:m0+1024],512))[3]
 inp=[g['target_initial_lcn'],g['reserve_initial_lcn'],*[65535 if q is None else q for q in g['slot_to_vcn']]]
 for name,pgs in [('target',4096),('reserve',64)]:
    identity=g[name+'_ino'];p=nt.mapstart(ml,identity*1024,1024,4096);r=nt.rec_decode(raw[p:p+1024],512)
    assert nt.get(r,44,'I')==identity and nt.get(r,16,'H')==g[name+'_sequence']
    rs=nt.data(r)[3];assert sum(z[2] for z in rs)==pgs and all(l is not None for _,l,n in rs)
    inp+= [len(rs),*[value for run in rs for value in run]]
 cmd=shlex.split(os.environ.get('POOL_VIEW_LOADER',''))+[os.environ['POOL_VIEW_BIN']]
 print(sp.check_output(cmd,input=(' '.join(map(str,inp))+'\n').encode()).decode().strip());assert H(root.read_bytes())==g['sha256']
if __name__=='__main__':main()
