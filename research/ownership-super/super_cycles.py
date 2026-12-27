#!/usr/bin/env python3
"""Real guest: ordinary fsyncs can share an eventual native HOME, while every
page remains readable and both files cold-remount normally through native NTFS."""
from pathlib import Path
import tempfile,subprocess as sp,os,struct
import super_gate as sg
import session_cycles as cg
rg=sg.rg;nt=rg.nt;B=rg.B
def tag(page):return struct.unpack_from('<I',page,B-4)[0]
def aggregate(v):
    table=b''.join(struct.pack('<I',rg.typed.crc(v[i:i+B])) for i in range(0,len(v),B))
    return rg.typed.crc(table)
def main():
    v,res=rg.payload();v=[v[0]]
    for e,ps in enumerate(cg.EDITS):
        goal=bytearray(v[-1])
        for j,p in enumerate(ps):goal[p*B:(p+1)*B]=bytes((e*61+j*37+k*11)%256 for k in range(B))
        v.append(bytes(goal))
    k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-super-cycles-') as name:
        t=Path(name);c=t/'pid1.c';exe=t/'pid1';native=t/'native'
        s=(rg.HERE/'range_bench_init.c').read_text();s=s[:s.index('int main(void)')]
        s=s.replace('static uint64_t ns(void)', 'static __attribute__((unused)) uint64_t ns(void)').replace('static void ctl(', 'static __attribute__((unused)) void ctl(')
        c.write_text(s+cg.BODY)
        for src,dst in [(c,exe),(rg.HERE.parent/'ownership-swap'/'guest_native_init.c',native)]:
            sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',src,'-o',dst],check=True)
        f=sg.generate(t,True,v[:3],res);img=f['image'];seed=img.read_bytes();bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        src=t/'module';sg.instrument(src,f);ko=rg.base.build(src,k)
        rd=rg.base.mkinit(t,[v[0]],ko,exe.read_bytes(),0,0,0);log=rg.base.runvm(k,img,rd)
        for token in ('SESSION_TWO_WRITERS=PASS','SS_OPEN epoch=0 serial=1','SS_CLOSED epoch=2 serial=2','SS_OPEN epoch=2 serial=3','SS_CLOSED epoch=4 serial=4',
                      'SUPER_SUPERSEDED epoch=1 by=2','SUPER_SUPERSEDED epoch=3 by=4','SUPER_HOME epoch=2 cursor=1','SUPER_HOME epoch=4 cursor=2'):
            nt.ck(token in log,token)
        assert log.count('SS_OPEN epoch=')==2 and log.count('SS_CLOSED epoch=')==2 and log.count('SUPER_HOME epoch=')==2
        rg.PAGES=cg.EDITS;prior=rg.exact(img,seed,f,v,res,4,bitmap)
        mask=bytearray(512);snap=[bytes(mask)];records={};tags={0:0}
        for e,ps in enumerate(cg.EDITS,1):
            old=bytes(mask)
            for i in ps:mask[i//8]^=1<<(i%8)
            data=b''.join(v[e][pg*B:pg*B+B] for pg in sorted(ps));snap.append(bytes(mask))
            baseline=0 if e<=2 else 2
            records[e]=sg.wire(f['cookie'],0,1 if e<=2 else 3,e,rg.typed.crc(data),old,mask,base_epoch=baseline,base_serial=baseline//2,base_tag=tags[baseline],
                               whole=aggregate(v[e]),prev=tags[e-1],base_mask=snap[baseline])
            tags[e]=tag(records[e])
        raw=img.read_bytes();c=f['ranges'][2]
        for e in [3,4]:
            off=c+(4+2*(e%2))*B;assert raw[off:off+2*B]==records[e]*2
        for kind,serial,g in [(1,3,2),(1,4,4),(2,1,2),(2,2,4)]:
            page=sg.wire(f['cookie'],kind,serial,g,tags[g],after=snap[g])
            off=c+((0 if kind==1 else 8)+2*(serial%2))*B;assert raw[off:off+2*B]==page*2
        rd=rg.typed.native_init(t,k,native.read_bytes(),[v[4],prior]);rg.base.runvm(k,img,rd,readonly=True)
        print('SUPER_CYCLES_PASS: four durably fsynced epochs/two native HOME commits, two no-edit cold remounts, independent logical checksum vectors+MFT+native files+bitmap',flush=True)
if __name__=='__main__':main()
