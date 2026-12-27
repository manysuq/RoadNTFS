#!/usr/bin/env python3
"""Exercise real Rust logical revalidation across two actual VFS mapping swaps.
There is no mixed WAL writer or runtime block-address setter here. Negative
checks return prior to any mutation and existing native probes check all bytes.
"""
from pathlib import Path
import tempfile,random,subprocess as sp,shutil,os,sys,hashlib
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-swap'))
import guest_swap_gate as g
def once(s,old,new):
 assert s.count(old)==1,old[:90];return s.replace(old,new)
def instrument(dst,header):
 g.instrument(dst,header);shutil.copyfile(HERE/'fixed_capture.rs',dst/'fixed_capture.rs')
 p=dst/'parser.rs';s=p.read_text();p.write_text(once(s,'mod swap_group_lab;','mod swap_group_lab;\n#[path="fixed_capture.rs"] mod fixed_capture_lab;'))
 p=dst/'guest_swap_kernel.h';s=p.read_text()
 pre='''struct fx_ticket {u64 epoch,owner,off,phys;u32 len;u16 seq,pad;};
static_assert(sizeof(struct fx_ticket)==40);
extern int rntfs_fx_ticket(void *,const void *,u64,u64,u16,u64,int,struct fx_ticket *,u8 *,u8 *);
static struct fx_ticket fx_first;
static bool fx_first_set;
#define FX_OFF (123UL*4096)
'''
 s=once(s,'static ssize_t swap_write(',pre+'static ssize_t swap_write(')
 s=once(s,'bool consumed=false,mutating=false,invalidating=false;', 'struct fx_ticket pending={}, fresh={}, rebased={};u64 stable=0;u32 digest=0;\n    bool consumed=false,mutating=false,invalidating=false;')
 s=once(s,'    mutating=true;', '''    /* Capture at the live CLEAN generation before this real S mutation. */
    rc=rntfs_fx_ticket(sb,mnt->parser,g/2,inode->i_ino,inode->i_generation,
         FX_OFF,0,&pending,a,b);if(rc)goto out;
    rc=rntfs_fx_ticket(sb,mnt->parser,g/2,inode->i_ino,inode->i_generation,
         FX_OFF,1,&pending,a,b);if(rc)goto out;
    if(pending.phys!=swap_ranges[(epoch-1)%2]+FX_OFF){rc=-EUCLEAN;goto out;}
    if(!fx_first_set){fx_first=pending;fx_first_set=true;}
    mutating=true;''')
 s=once(s,'    data->write_verified=false;', '''    data->write_verified=false;
    /* Before a different F engine could reuse a captured physical target:
     * read stable generation again, then rederive native owner/run/bitmap. */
    rc=swap_select(sb,a,b,&stable,&digest);if(rc||stable!=2*epoch){rc=-EUCLEAN;goto out;}
    rc=rntfs_fx_ticket(sb,mnt->parser,stable/2,inode->i_ino,inode->i_generation,
         FX_OFF,1,&pending,a,b);if(rc!=-ESTALE){rc=-EUCLEAN;goto out;}
    rebased=pending;rebased.epoch=stable/2;
    rc=rntfs_fx_ticket(sb,mnt->parser,stable/2,inode->i_ino,inode->i_generation,
         FX_OFF,1,&rebased,a,b);if(rc!=-EUCLEAN){rc=-EUCLEAN;goto out;}
    rc=rntfs_fx_ticket(sb,mnt->parser,stable/2,inode->i_ino,inode->i_generation,
         FX_OFF,0,&fresh,a,b);if(rc)goto out;
    rc=rntfs_fx_ticket(sb,mnt->parser,stable/2,inode->i_ino,inode->i_generation,
         FX_OFF,1,&fresh,a,b);if(rc||fresh.phys!=swap_ranges[epoch%2]+FX_OFF){rc=-EUCLEAN;goto out;}
    if(epoch==2){
        if(fx_first.phys!=fresh.phys){rc=-EUCLEAN;goto out;}
        rc=rntfs_fx_ticket(sb,mnt->parser,stable/2,inode->i_ino,inode->i_generation,
            FX_OFF,1,&fx_first,a,b);if(rc!=-ESTALE){rc=-EUCLEAN;goto out;}
        pr_info("FIXED_PLAN_ABA same_actual_extent=1 old_epoch_refused=1\\n");
    }
    pr_info("FIXED_PLAN_PROOF epoch=%u stale_refused=1 forged_current_refused=1 rederived=1\\n",epoch);''')
 p.write_text(s)
def main():
 assert __debug__ and os.geteuid()!=0;k=Path(os.environ['RK_SWAP_MODULES']).resolve()
 v=[random.Random(seed).randbytes(g.N) for seed in (3102,8673,404)];reserved=random.Random(91).randbytes(g.N)
 with tempfile.TemporaryDirectory(prefix='rntfs-fixed-plan-') as name:
  root=Path(name);exe=root/'pid1';sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror',g.HERE/'guest_swap_init.c','-o',exe],check=True)
  for split in (False,True):
   t=root/('split' if split else 'shared');t.mkdir();image,head,groups,b,r,cookie=g.generate(t,split,v,reserved);seed=image.read_bytes();bmp=g.nt.cli('ntfscat',str(image),'/$Bitmap')
   instrument(t/'src',head);ko=g.build(t/'src',k);rd=g.mkinit(t,v,ko,exe.read_bytes(),0,0,0);img=t/'test.img';shutil.copyfile(image,img)
   log=g.runvm(k,img,rd);assert 'SWAP_GUEST_ACK=2' in log and log.count('stale_refused=1 forged_current_refused=1 rederived=1')==2 and 'FIXED_PLAN_ABA same_actual_extent=1 old_epoch_refused=1' in log
   assert log.count('sectors='+str(32768+6*8+len(b)*8))==2
   g.exact_raw(img,seed,groups,b,r,2,v,bmp);assert image.read_bytes()==seed
   print('CAPTURE_NATIVE_VFS_PASS',split,'generation mismatch, address mismatch despite relabel, correct native replan, ABA; no added writes, not a shared persistent ledger',flush=True)
if __name__=='__main__':main()
