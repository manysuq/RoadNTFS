#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only native SI-action coordinate preflight on generated regular fixtures.
No log producer, metadata write, mount, device/image argument or recovery mode.
"""
import json,os,stat,sys,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'registered-sf'))
import stock_matrix as sm
gate,nt,rg=sm.gate,sm.nt,sm.rg
B=4096;RS=1024;SEC=512

def resident(rec,kind,minimum):
    matches=[(p,n)for t,p,n in nt.attrs(rec)if t==kind]
    assert len(matches)==1
    p,n=matches[0]
    assert not rec[p+8] and not rec[p+9] and nt.get(rec,p+12,'H')==0
    size=nt.get(rec,p+16,'I');off=nt.get(rec,p+20,'H')
    assert off>=24 and size>=minimum and off+size<=n
    return p,n,off,size

def stream(rec):
    p,n,_,runs=nt.data(rec)
    alloc,length,init=(nt.get(rec,p+i,'Q')for i in [40,48,56])
    assert init==length and alloc==sum(k for _,_,k in runs)*B and length<=alloc
    assert all(v>=0 and l>0 and k>0 for v,l,k in runs)
    return runs,alloc,length

def cluster_set(runs):
    out=set();vcn=0
    for v,l,n in runs:
        assert v==vcn and not out.intersection(range(l,l+n))
        out.update(range(l,l+n));vcn+=n
    return out

def run():
    assert os.geteuid()!=0
    vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
    out=[]
    with tempfile.TemporaryDirectory(prefix='rntfs-native-si-preflight-')as tmp:
        z=Path(tmp)
        for density in ('sparse','dense'):
            t=z/density;t.mkdir()
            f=gate.prep(t,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            img=f['image'];assert stat.S_ISREG(img.stat().st_mode) and not img.is_symlink()
            seed=img.read_bytes();assert len(seed)==128<<20
            sector=nt.get(seed,11,'H');cluster=sector*seed[13]
            raw_rs=nt.get(seed,64,'b');record_size=2**(-raw_rs)if raw_rs<0 else cluster*raw_rs
            assert (sector,cluster,record_size)==(SEC,B,RS)
            first=nt.get(seed,48,'Q')*B;raw_mft=seed[first:first+RS];mft=nt.rec_decode(raw_mft,SEC)
            mft_runs,mft_alloc,mft_length=stream(mft)
            assert nt.mapstart(mft_runs,0,RS,B)==first and nt.get(mft,44,'I')==0
            def decode(number):
                assert 0<=number<mft_length//RS
                at=nt.mapstart(mft_runs,number*RS,RS,B)
                rec=nt.rec_decode(seed[at:at+RS],SEC)
                assert nt.get(rec,44,'I')==number and nt.get(rec,22,'H')&1
                return at,rec
            _,mirr=decode(1);mr,ma,ms=stream(mirr)
            _,log=decode(2);lr,la,ls=stream(log)
            va,volume=decode(3)
            vp,_,vo,vn=resident(volume,0x70,12)
            volflags=nt.get(volume,vp+vo+10,'H');assert not volflags&1
            assert ms>=4*RS and ms%RS==0
            mirror_at=nt.mapstart(mr,3*RS,RS,B)
            assert seed[va:va+RS]==seed[mirror_at:mirror_at+RS]
            target=f['ids'][0];ta,tr=decode(target);assert target*RS>=ms
            assert nt.get(tr,22,'H')==1 and nt.get(tr,32,'Q')==0 and nt.get(tr,18,'H')==1
            target_runs,_,ts=stream(tr);assert ts==len(v) and ts%B==0
            assert nt.cli('ntfscat',str(img),'/stream.bin')==v
            p,n,off,size=resident(tr,0x10,32)
            pos=p+off+8;undo=bytes(tr[pos:pos+16]);assert len(undo)==16
            usa,nusa=nt.get(tr,4,'H'),nt.get(tr,6,'H')
            assert usa+2*nusa<=p and nusa==RS//SEC+1
            # This fixture puts both SI values and FILE LSN in sector 0;
            # still no implied sector atomicity or permission to bypass USA.
            assert pos+16<=SEC-2
            vcn=target*RS//B;cluster_off=(target*RS%B)//SEC
            lcn=nt.mapstart(mft_runs,vcn*B,B,B)//B
            assert (vcn*B+cluster_off*SEC)//RS==target and lcn*B+cluster_off*SEC==ta
            assert all(vv>=0 and ll>0 and kk>0 for vv,ll,kk in lr)
            lograw=b''.join(seed[l*B:(l+k)*B]for _,l,k in lr)
            assert len(lograw)==la==ls and lograw==nt.cli('ntfscat',str(img),'/$LogFile')
            assert len(lograw)>=50*B and len(lograw)%B==0 and set(lograw)=={255}
            # Narrow geometric disjointness and allocation checks for these
            # named native streams; not the all-owner kernel census.
            groups=[cluster_set(x)for x in [mft_runs,mr,lr,target_runs]]
            assert all(not a&b for i,a in enumerate(groups)for b in groups[:i])
            bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
            assert all((bitmap[c//8]>>(c%8))&1 for g in groups for c in g)
            # Independent restart validators vs Linux's in-memory fallback
            # initializer. Calculations only; no LSN is allocated/written.
            seqbits_validator=67-ls.bit_length()
            seqbits_initializer=67-((ls//SEC-1).bit_length()+9)
            assert img.read_bytes()==seed
            row=dict(case=density,seed_sha256=sm.sha(seed),sector=sector,cluster=cluster,record_size=record_size,
                     mft_records=mft_length//RS,mft_ref_sequence=nt.get(mft,16,'H'),
                     target_record=target,target_sequence=nt.get(tr,16,'H'),target_file_lsn_before=nt.get(tr,8,'Q'),
                     candidate_target_vcn=vcn,candidate_page_lcn=lcn,candidate_cluster_off_sectors=cluster_off,
                     candidate_record_off=p,candidate_attr_off=off+8,candidate_redo_undo_len=16,
                     target_si_value_len=size,si_payload_offset_in_file=pos,target_mft_physical_byte=ta,
                     volume_flags=volflags,volume_primary_mirror_equal=True,mft_mirror_records=ms//RS,
                     log_record_sequence=nt.get(log,16,'H'),log_size=ls,log_runs=lr,log_empty_ff=True,
                     log_page_model=B,v1x_first_record_page=4*B,seq_bits_validator=seqbits_validator,
                     seq_bits_linux_initializer=seqbits_initializer,
                     same_native_image=True,full_kernel_census=False,journal_written=False)
            out.append(row);print('NATIVE_SI_PREFLIGHT '+json.dumps(row),flush=True)
    return out
if __name__=='__main__':
    assert len(sys.argv)==1
    print('NATIVE_SI_PREFLIGHT_PASS rows='+str(len(run())))
