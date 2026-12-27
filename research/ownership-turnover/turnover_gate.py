#!/usr/bin/env python3
"""Positive synthetic S-only policy. No changes to the on-disk selector:
maintenance is a verified regular ownership exchange with unchanged DATA."""
import sys,tempfile,os
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-pool-write'))
import pool_write_gate as pg
R=pg.R;rg=pg.rg
def instrument(dst,f):
    pg.instrument(dst,f);p=dst/'guest_swap_rust.rs';s=p.read_text()
    i=s.index('#[path = "pool_map.rs"]');a=s[:i];s=s[i:]
    s=R(s,'pool_map::Error::Capacity=>EOPNOTSUPP','pool_map::Error::Capacity=>TR_ENOSPC')
    s=R(s,'return Err(EOPNOTSUPP);\n    }\n    rec.copy_within(end..used,newend);','return Err(TR_ENOSPC);\n    }\n    rec.copy_within(end..used,newend);')
    p.write_text(a+"const TR_ENOSPC:i32=-28;\n"+s)
    p=dst/'guest_swap_kernel.h';s=p.read_text()
    s=R(s,'w->prior,w->expected_old,w->decoded);\n    if(rc)return rc;','w->prior,w->expected_old,w->decoded);\n    if(rc)return rc==-ENOSPC?-EUCLEAN:rc;')
    i=s.index('static int typed_publish_locked(');j=s.index('/* Capture is by logical offset',i);a=s[:i];z=s[j:];s=s[i:j]
    s=R(s,'static int typed_publish_locked(struct inode *inode,const struct rntfs_buffered_batch *batch)','''struct tr_input {const struct rntfs_buffered_batch *b;const u16 *page;const u8 *src;size_t n;};
static size_t tr_v(const struct tr_input *x,size_t i){return x->b?folio_pos(x->b->folios[i])/B:x->page[i];}
static int tr_publish_locked(struct inode *inode,const struct tr_input *tx,bool *capacity)''')
    s=s.replace('batch->count','tx->n').replace('batch->data','tx->src')
    s=R(s,'if(i&&folio_pos(batch->folios[i-1])>=folio_pos(batch->folios[i]))','if(v>=PS_N||(i&&tr_v(tx,i-1)>=v))')
    s=s.replace('folio_pos(batch->folios[i])/B','tr_v(tx,i)')
    assert 'batch->' not in s
    s=R(s,'    if(!mnt->sp_crc||','    *capacity=false;\n    if(!mnt->sp_crc||!ps_valid(mnt->range_side)||')
    s=R(s,'rc=ps_change(w->prior,w->next,v);if(rc)goto out;','rc=ps_change(w->prior,w->next,v);if(rc){if(rc==-ENOSPC)*capacity=true;goto out;}')
    s=R(s,'    rc=expected(mnt,w,epoch);if(rc)goto out;','    rc=expected(mnt,w,epoch);if(rc){if(rc==-ENOSPC)*capacity=true;goto out;}')
    s=R(s,'    rc=ss_open(sb,w);if(rc)goto out;','''    if(!tx->b && (memchr_inv(w->next,0,RMASK)||memcmp(w->sp_next,mnt->sp_crc,sizeof(w->sp_next)))){rc=-EUCLEAN;goto out;}
    rc=ss_open(sb,w);if(rc)goto out;''')
    p.write_text(a+s+(HERE/'turnover_kernel.h').read_text()+'\n'+z)
if __name__=='__main__':
    v,res=rg.payload();k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory() as name:
        t=Path(name);f=pg.generate(t,True,v,res[:pg.K*pg.B]);instrument(t/'src',f);rg.base.build(t/'src',k)
    print('POOL_TURNOVER_BUILD_PASS')
