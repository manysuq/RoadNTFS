#!/usr/bin/env python3
"""Positive synthetic guest lab only; actual enrolled pair and full native checks."""
from pathlib import Path
import tempfile,sys,os
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-turnover'))
import turnover_gate as tt
R=tt.R;pg=tt.pg;rg=tt.rg
def instrument(dst,f):
 tt.instrument(dst,f);(dst/'coalesced_plan.h').write_bytes((HERE/'coalesced_plan.h').read_bytes());p=dst/'guest_swap_kernel.h';s=p.read_text()
 s=R(s,'size_t n;};\nstatic size_t tr_v','size_t n;bool coalesced;};\nstatic size_t tr_v')
 # The startup/cursor/full native map remains validated through the original
 # common write path. Requesting headroom never publishes an incomplete ACK.
 s=R(s,'static int tr_publish_locked(','static unsigned int ce_free(const u8 *);\nstatic int tr_publish_locked(')
 s=R(s,'    rc=expected(mnt,w,epoch);if(rc){if(rc==-ENOSPC)*capacity=true;goto out;}','''    rc=expected(mnt,w,epoch);if(rc){if(rc==-ENOSPC)*capacity=true;goto out;}
    if(tx->b && tx->n<=2 && ce_free(w->next)<2){*capacity=true;rc=-ENOSPC;goto out;}''')
 s=R(s,'if(!tx->b && (memchr_inv','if(!tx->b && !tx->coalesced && (memchr_inv')
 i=s.index('static int typed_publish_locked(struct inode *inode,const struct rntfs_buffered_batch *b)');s=s[:i]+(HERE/'coalesced.h').read_text()+'\n'+s[i:]
 s=R(s,' rc=tr_recenter(inode,b);if(rc)return rc;',''' if(b->count<=CE_MAX_USER){
   bool unfit=false;rc=ce_publish(inode,b,&unfit);
   if(!unfit)return rc;
   if(rc!=-ENOSPC)return -EUCLEAN;
 }
 rc=tr_recenter(inode,b);if(rc)return rc;''')
 p.write_text(s)
if __name__=='__main__':
 v,res=rg.payload();k=Path(os.environ['RK_SWAP_MODULES']).resolve()
 with tempfile.TemporaryDirectory()as name:
  t=Path(name);f=pg.generate(t,True,v,res[:pg.K*pg.B]);instrument(t/'src',f);rg.base.build(t/'src',k)
 print('COALESCED_BUILD_PASS')
