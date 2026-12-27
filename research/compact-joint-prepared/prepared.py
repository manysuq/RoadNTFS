#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Pass a normal synchronous S proposal directly to the shared kernel publisher."""
from pathlib import Path
import sys,shutil
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'compact-joint-layout'))
import layout as l
R=l.R;j=l.j;rg=j.rg;B=j.B
def setup(dst,f):
    l.setup(dst,f)
    # Give true new-record capacity an exclusive return value. An error
    # constructing the CURRENT native FILE is never a fallback opportunity.
    p=dst/'guest_swap_rust.rs';s=p.read_text()
    s=R(s,'pool_map::Error::Capacity=>EOPNOTSUPP','pool_map::Error::Capacity=>-28')
    s=R(s,'if newused>allocated|| (newused>used&&rec[used..newused].iter().any(|b|*b!=0)){','if newused>allocated{return Err(-28); }\n    if newused>used&&rec[used..newused].iter().any(|b|*b!=0){')
    p.write_text(s)
    p=dst/'guest_swap_kernel.h';s=p.read_text()
    i=s.index('static int typed_publish_locked(');end=s.index('/* Capture is by logical offset',i);a=s[:i];z=s[end:];hot=s[i:end]
    hot=R(hot,'static int typed_publish_locked(struct inode *inode,const struct rntfs_buffered_batch *batch)','''/* Same slow native validation and same S wire; only the source view differs. */
struct jx_input {const struct rntfs_buffered_batch *batch;const u16 *page;const u8 *src,*prior,*proposed;size_t n;u64 epoch,layout;};
static size_t jx_v(const struct jx_input *x,size_t i){return x->batch?folio_pos(x->batch->folios[i])/B:x->page[i];}
static int jx_publish(struct inode *inode,const struct jx_input *tx)''')
    hot=R(hot,'if(i&&folio_pos(batch->folios[i-1])>=folio_pos(batch->folios[i]))','if(v>=PS_N||(i&&jx_v(tx,i-1)>=v))')
    hot=hot.replace('folio_pos(batch->folios[i])/B','jx_v(tx,i)').replace('batch->count','tx->n').replace('batch->data','tx->src')
    hot=R(hot,'    rc=expected(mnt,w,epoch);if(rc)goto out;', '''    if(!tx->batch && (!tx->prior||!tx->proposed||tx->epoch!=epoch||tx->layout!=mnt->jf_layout||
         memcmp(tx->prior,w->prior,RMASK)||memcmp(tx->proposed,w->next,RMASK))){rc=-ESTALE;goto out;}
    rc=expected(mnt,w,epoch);if(rc)goto out;''')
    hot+='''static int typed_publish_locked(struct inode *inode,const struct rntfs_buffered_batch *b)
{
 const struct jx_input t={.batch=b,.src=b->data,.n=b->count};return jx_publish(inode,&t);
}
'''
    s=a+hot+z
    start=s.index('static bool joint_auto=true;')
    # These are genuine post-ACK ordinary tests, not an automatic choice on
    # existing systems. New planner replaces only the optional sync router.
    s=s[:start]+(D/'direct.h').read_text();p.write_text(s)
    shutil.copyfile(D/'coalesced_plan.h',dst/'coalesced_plan.h')
