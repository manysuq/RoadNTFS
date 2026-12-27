#!/usr/bin/env python3
"""S-only private-session lab: native dirty flags are session-scoped,
two replicated complete masks stay selected after HOME. Never a real device."""
from pathlib import Path
import tempfile,sys,struct,os,shutil,subprocess as sp
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-range'))
import range_compact as prior
import range_gate as rg
nt=rg.nt;B=rg.B
def wire(cookie,head,serial,gen,crc=0,before=None,after=None):
    p=bytearray(B);p[:8]=b'RNSSHD01' if head else b'RNSSMF01';p[8:40]=cookie
    struct.pack_into('<QQ',p,40,serial,gen)
    struct.pack_into('<I',p,56,crc);p[576:1088]=bytes(512) if after is None else after
    if not head:p[64:576]=bytes(512) if before is None else before
    struct.pack_into('<I',p,B-4,rg.typed.crc(p[:-4]));return bytes(p)
def generate(t,split,v,res):
    f=prior.generate(t,split,v,res)
    with f['image'].open('r+b') as out:
        c=f['ranges'][2];out.seek(c);out.write(bytes(rg.typed.CTL))
        for o,h in [(0,True),(4*B,False)]:
            out.seek(c+o);out.write(wire(f['cookie'],h,0,0)*2)
        out.flush();os.fsync(out.fileno())
    return f
def instrument(dst,f):
    prior.instrument(dst,f)
    for x in ('session_wire.h','session_state.h'):shutil.copyfile(HERE/x,dst/x)
    p=dst/'vfs.c';s=p.read_text();p.write_text(rg.replace1(s,'    u8 range_side[512];','    u64 ss_serial,ss_base;u32 ss_tag;\n    u8 range_side[512];'))
    p=dst/'guest_swap_kernel.h';s=p.read_text()
    # Do not compile the earlier selector/descriptor protocol into this fixture.
    s=rg.between(s,'static u64 desc_at(', '#define OLD(w)', '')
    s=rg.between(s,'static int load_desc(', 'static int home_check(', '')
    s=rg.between(s,'static int finish_home(', 'static int swap_mount(', '#include "session_wire.h"\n#include "session_state.h"\n')
    s=rg.between(s,'    struct typed_choice s={};bool clean=false;int rc=-EUCLEAN;', '    if(sb_rdonly(sb)', '    int rc=-EUCLEAN;\n')
    start=s.index('static int swap_mount(');e=s.index('out:kvfree(w);return rc;',start)
    b=s.index('    rc=fence(sb);',start)
    s=s[:b]+'    rc=fence(sb);if(!rc)rc=ss_verify_open(sb,w);\n'+s[e:]
    s=rg.replace1(s,'rc=finish_home(inode->i_sb,a->w,&a->s,true);','rc=ss_home(inode->i_sb,a->w);')
    s=rg.replace1(s,'struct typed_choice selected={},s={};size_t mapsz=', 'struct typed_choice s={};struct ss_rec *decision=NULL;size_t mapsz=')
    s=rg.replace1(s,'u64 epoch=mnt->typed_epoch,phys=0,span=0,at;bool clean=false;int rc=-EUCLEAN;','u64 epoch=mnt->typed_epoch,phys=0,span=0;int rc=-EUCLEAN;')
    b=s.index('    rc=fence(sb);',s.index('static int typed_publish_locked('));e=s.index('    memcpy(w->prior,mnt->range_side',b)
    s=s[:b]+'''    if(epoch>=LIMIT_EPOCH){rc=-EOVERFLOW;goto out;}
    decision=kvzalloc(sizeof(*decision),GFP_NOFS);if(!decision){rc=-ENOMEM;goto out;}
'''+s[e:]
    b=s.index('    s=(struct typed_choice)',s.index('static int typed_publish_locked('));e=s.index('    for(i=0;i<batch->count;i++){',b)
    s=s[:b]+'''    /* The complete future parser, physical destinations, preservation of
     * unrelated records and both possible masks are validated before OPEN. */
    rc=ss_open(sb,w);if(rc)goto out;
    s=(struct typed_choice){.seq=epoch+1,.attempt=epoch+1,.old_epoch=epoch,.state=ACTIVE};
'''+s[e:]
    b=s.index('    swap_pause(3);',s.index('static int typed_publish_locked('));e=s.index('    /* No operation can fail',b)
    s=s[:b]+'''    rc=ss_decide(sb,w,decision,epoch+1,typed_crc(batch->data,batch->count*B));if(rc)goto out;
'''+s[e:]
    s=rg.replace1(s,'out:kvfree(future);kvfree(w);kfree(a);','out:kvfree(decision);kvfree(future);kvfree(w);kfree(a);')
    s=rg.replace1(s,'    if(rc)pr_err("TYPED_UNCLEAN_SHUTDOWN=', '    if(!rc)rc=ss_shutdown_after_home(sb);\n    if(rc)pr_err("TYPED_UNCLEAN_SHUTDOWN=')
    p.write_text(s)
def normal(split):
    v,res=rg.payload();k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-session-regular-') as name:
        t=Path(name);exe=t/'pid1';native=t/'native'
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',rg.guest_src(t),'-o',exe],check=True)
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',rg.HERE.parent/'ownership-swap'/'guest_native_init.c','-o',native],check=True)
        f=generate(t,split,v,res);img=f['image'];seed=img.read_bytes();bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        src=t/'src';instrument(src,f);ko=rg.base.build(src,k)
        rd=rg.base.mkinit(t,v,ko,exe.read_bytes(),0,0,0);log=rg.base.runvm(k,img,rd);rd.unlink()
        for line in ['SS_OPEN epoch=0 serial=1','TYPED_DRAIN actor=reuse epoch=1','TYPED_WB epoch=2 pages=2 members=2','SS_CLOSED epoch=2 serial=2','TYPED_SHUTDOWN epoch=2']:
            nt.ck(line in log,line)
        a=rg.exact(img,seed,f,v,res,2,bitmap)
        raw=img.read_bytes();c=f['ranges'][2];mask=bytearray(512);old=bytes(mask)
        for e,pgs in enumerate(rg.PAGES,1):
            old=bytes(mask)
            for i in pgs:mask[i//8]^=1<<(i%8)
            data=b''.join(v[e][pg*B:pg*B+B] for pg in sorted(pgs))
            off=c+(4+2*(e%2))*B
            assert raw[off:off+2*B]==wire(f['cookie'],False,1,e,rg.typed.crc(data),old,mask)*2
        tag=struct.unpack_from('<I',raw,c+4*B+B-4)[0]
        for serial,gen in [(1,0),(2,2)]:
            o=c+(serial%2)*2*B;h=wire(f['cookie'],True,serial,gen,tag if gen else 0,after=mask if gen else None)
            assert raw[o:o+2*B]==h*2
        cold=rg.base.mkinit(t,v,ko,exe.read_bytes(),1,0,2);lg=rg.base.runvm(k,img,cold)
        nt.ck('SS_MOUNT epoch=2 serial=2' in lg and 'SS_OPEN' not in lg,'cold read-only workload must not open another writer session')
        nt.ck(img.read_bytes()==raw,'no image mutation on stable read-only workload')
        rd=rg.typed.native_init(t,k,native.read_bytes(),[v[2],a]);rg.base.runvm(k,img,rd,readonly=True)
        print('SESSION_ORDINARY_PASS',('split' if split else 'shared'),'2 sparse buffered fsyncs, full target/reserve/bitmap, closed no-edit remount, stock ntfs3 read-only',flush=True)
if __name__=='__main__':
    args=sys.argv[1:]
    if args==['bench']:
        import range_bench;range_bench.bench(3,generator=generate,builder=instrument)
    elif args in (['shared'],['split']):normal(args==['split'])
    else:raise SystemExit('usage: session_gate.py shared|split|bench')
