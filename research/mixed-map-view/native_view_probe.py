#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read only a clean synthetic image, never a device. Compare the actual MFT runlists with a selected mask."""
import argparse,hashlib,json,os,stat,sys,tempfile
from pathlib import Path
from test_map_view import P,U,bind,materialize,expand,span
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ownership-swap'))
import ownership_swap_fixture as nt

def probe(img,manifest):
    m=json.loads(manifest.read_text())
    fd=os.open(img,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f, tempfile.TemporaryDirectory() as tmp:
        st=os.fstat(f.fileno())
        assert stat.S_ISREG(st.st_mode) and st.st_size==128*1024*1024
        def digest():
            f.seek(0)
            h=hashlib.sha256()
            while b:=f.read(262144):h.update(b)
            return h.hexdigest()
        assert digest()==m['sha256']
        def rd(at,n):
            assert 0<=at<=st.st_size-n
            f.seek(at);p=f.read(n);assert len(p)==n;return p
        boot=rd(0,512)
        assert (nt.get(boot,11,'H'),boot[13],nt.get(boot,64,'b'))==(512,8,-10)
        mft_base=nt.get(boot,48,'Q')*4096;first=nt.rec_decode(rd(mft_base,1024),512)
        mft=nt.data(first)[3]
        def own(file):
            ino,seq=m[file+'_mft'],m[file+'_seq']
            off=nt.mapstart(mft,ino*1024,1024,4096);rec=nt.rec_decode(rd(off,1024),512)
            assert nt.get(rec,44,'I')==ino and nt.get(rec,16,'H')==seq
            attr,_,_,runs=nt.data(rec)
            assert nt.get(rec,attr+40,'Q')==nt.get(rec,attr+48,'Q')==nt.get(rec,attr+56,'Q')==P*4096
            return runs
        target,scratch=own('target'),own('spare')
        a,b=m['anchors_bytes'];assert not a%4096 and not b%4096
        lib=bind(tmp);v=materialize(lib,m['layout_epoch'],(a//4096,b//4096),target,scratch)
        selected=[i for i in range(P) if v.bits[i//8] & (1<<(i%8))]
        assert selected==m['side_1_vcn']
        t,s=expand(target),expand(scratch)
        tested=0
        for n in range(1,5):
            for i in range(P-n+1):
                assert span(lib,v,v.epoch,i,t[i:i+n],s[i:i+n]);tested+=1
        assert digest()==m['sha256']
        return dict(image_sha256=m['sha256'],epoch=m['layout_epoch'],anchors_bytes=m['anchors_bytes'],
                    target_runs_vcn_lcn_count=target,scratch_runs_vcn_lcn_count=scratch,
                    side_1_vcn=selected,verified_overlapping_windows=tested,
                    ordinary_image_data_unchanged=True,scope='native NTFS FILE DATA reopened read-only; no kernel F-write or unified S/F commit claimed')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('image',type=Path);p.add_argument('manifest',type=Path);a=p.parse_args()
    print(json.dumps(probe(a.image,a.manifest),indent=2))
