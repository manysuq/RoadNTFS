#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read only offline regular 128 MiB positive fixture. An offline eight-step
history has NO persistent selector/epoch; the probe does not invent one."""
import argparse,hashlib,json,os,stat,sys,tempfile
from pathlib import Path
import test_compact_view as c
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ownership-swap'))
import ownership_swap_fixture as nt
def inspect(img,manifest):
    m=json.loads(manifest.read_text())
    assert m['stock_ntfs3_read_only'] and m['volume_bytes']==128*(1<<20) and m['target_clusters']==4096
    fd=os.open(img,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f, tempfile.TemporaryDirectory() as scratch:
        st=os.fstat(f.fileno());assert stat.S_ISREG(st.st_mode) and st.st_size==m['volume_bytes']
        def digest():
            f.seek(0);out=hashlib.sha256()
            while b:=f.read(262144):out.update(b)
            return out.hexdigest()
        assert digest()==m['sha256']
        def rd(at,n):
            assert 0<=at<=st.st_size-n;f.seek(at);b=f.read(n);assert len(b)==n;return b
        boot=rd(0,512);assert (nt.get(boot,11,'H'),boot[13],nt.get(boot,64,'b'))==(512,8,-10)
        mft_base=nt.get(boot,48,'Q')*4096;first=nt.rec_decode(rd(mft_base,1024),512);mft=nt.data(first)[3]
        def own(name):
            ino,seq=m[name+'_ino'],m[name+'_sequence'];off=nt.mapstart(mft,ino*1024,1024,4096)
            rec=nt.rec_decode(rd(off,1024),512);assert nt.get(rec,44,'I')==ino and nt.get(rec,16,'H')==seq
            attr,_,_,runs=nt.data(rec);size=4096*m[name+'_clusters']
            assert nt.get(rec,attr+40,'Q')==nt.get(rec,attr+48,'Q')==nt.get(rec,attr+56,'Q')==size
            h=hashlib.sha256()
            for vcn,lcn,n in runs:h.update(rd(lcn*4096,n*4096))
            assert h.hexdigest()==m[name+'_sha256']
            return runs
        tr,sr=own('target'),own('reserve');assert list(map(list,tr))==m['target_runs'] and list(map(list,sr))==m['reserve_runs']
        # The C adapter needs a caller token for its live span interface; zero
        # is deliberately NOT reported as a native persisted mapping epoch.
        lib=c.bind(scratch);tmp=c.observe(lib,0,m['target_initial_lcn'],m['reserve_initial_lcn'],m['reserve_clusters'],tr,sr)
        bound={i:v for i,v in enumerate(m['slot_to_vcn']) if v is not None}
        assert len(bound)>1 and c.check(lib,tmp,c.flatten(tr),bound)==16378 and digest()==m['sha256']
        return dict(image_sha256=m['sha256'],target_clusters=4096,reserve_clusters=m['reserve_clusters'],
             native_target_runs=len(tr),native_reserve_runs=len(sr),actual_slot_map=bound,
             target_sha256=m['target_sha256'],reserve_sha256=m['reserve_sha256'],
             checked_overlapping_F_windows=16378,ordinary_file_unchanged=True,persisted_epoch=None,
             scope='offline regular native NTFS layout reopened; no kernel F-write or WAL for this compact pool claimed')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('image',type=Path);a.add_argument('manifest',type=Path);v=a.parse_args()
    print(json.dumps(inspect(v.image,v.manifest),indent=2))
