#!/usr/bin/env python3
"""Real QEMU prepublication refusal and read-only rejection of apparent ACTIVE.
Generate only new temporary ordinary images; check every byte on refusal."""
import tempfile,subprocess as sp,shutil,struct,os,sys
from pathlib import Path
from range_gate import HERE,B,generate,instrument,payload,guest_src,typed,base,nt,marker
def main():
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();v,res=payload()
    with tempfile.TemporaryDirectory(prefix='rntfs-range-negative-') as name:
        t=Path(name);exe=t/'pid1'
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',guest_src(t),'-o',exe],check=True)
        f=generate(t,True,v,res);s=t/'module';instrument(s,f);ko=base.build(s,k)
        seed=f['image'];img=t/'fresh.img';shutil.copyfile(seed,img)
        rd=base.mkinit(t,v,ko,exe.read_bytes(),7,0,0)
        log=base.runvm(k,img,rd);assert 'RANGE_CAPACITY_REFUSAL=PASS' in log
        assert 'RANGE_DATA pages=' not in log and img.read_bytes()==seed.read_bytes()
        img.unlink();rd.unlink()
        img=t/'active.img';shutil.copyfile(seed,img);rd=base.mkinit(t,v,ko,exe.read_bytes(),0,14,0)
        base.runvm(k,img,rd,14);rd.unlink()
        ctl=f['ranges'][2];off=ctl+4*B;cases=['payload','wrong_delta','precedence','alias','volume-bitmap','other-format','both-decisions-lost']
        for case in cases:
            cur=t/'broken.img';shutil.copyfile(img,cur)
            ref=bytearray(cur.read_bytes())
            if case=='payload':
                # VCN17 toggled back to physical side 0 in epoch two.
                ref[f['ranges'][0]+17*B]^=0x40
            elif case=='wrong_delta':
                # Internally consistent CRCs are insufficient: mask cannot
                # change independently of the exact native group or payload.
                ref[off+768+5]^=1
                d=typed.crc(ref[off:off+typed.DP*B])
                for sq,st in [(4,typed.GUARD),(5,typed.ACTIVE)]:
                    a=ctl+(sq%2)*2*B;ref[a:a+2*B]=marker(f['cookie'],st,sq,2,1,d)*2
            elif case=='precedence':
                d=struct.unpack_from('<I',ref,ctl+2*B+72)[0]
                ref[ctl:ctl+2*B]=marker(f['cookie'],typed.CLEAN_OLD,4,2,1,d)*2
            elif case=='alias':
                p=f['alias_pos'];ref[p:p+1024]=nt.rename_run(ref[p:p+1024],512,f['al_lcn'],f['ranges'][0]//B,len(v[0]),B)
            elif case=='volume-bitmap':
                lcn=f['ranges'][1]//B+3000;p=nt.mapstart(f['vb'],lcn//8,1,B)
                ref[p]&=~(1<<(lcn%8))
            elif case=='other-format':
                ref[ctl:ctl+B]=typed.marker(f['cookie'],typed.GUARD,4,2,1,0)
            elif case=='both-decisions-lost':
                # No valid selected/fallback marker exists. Cannot treat prior
                # apparent CLEAN as permission to write.
                ref[ctl:ctl+4*B]=bytes(4*B)
            cur.write_bytes(ref);rd=base.mkinit(t,v,ko,exe.read_bytes(),2,0,0)
            log=base.runvm(k,cur,rd)
            assert 'SWAP_GUEST_REFUSAL=PASS' in log and cur.read_bytes()==ref,case
            print('RANGE_READ_ONLY_REFUSAL_PASS',case,flush=True)
            rd.unlink();cur.unlink()
if __name__=='__main__':main()
