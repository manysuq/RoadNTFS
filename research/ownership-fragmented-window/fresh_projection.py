#!/usr/bin/env python3
"""Fresh two-way native span admission; does not change validation or barriers."""
from pathlib import Path
import tempfile,os
import extent_io as extent
import tail_gate
fw=extent.fw;rg=fw.rg;R=fw.R
wire=extent.wire;prep=extent.prep
def build(dst,base=extent.stamped):
 extent.build(dst,base)
 p=dst/'pool_map.h';s=p.read_text();i=s.index('static int wf_data(struct super_block');s=s[:i]+(fw.D/'fresh_projection.h').read_text()+'\n'+s[i:]
 s=R(s,'static int wf_data(struct super_block *sb,const u8 *view,const struct rntfs_buffered_batch *batch)','static int wf_data(struct super_block *sb,const u8 *view,const struct ep_plan *plan,const struct rntfs_buffered_batch *batch)')
 s=R(s,'u64 p=rphys(mnt,view,folio_pos(batch->folios[i])/B),end;', 'u64 p=ep_byte(plan,folio_pos(batch->folios[i])/B),end;')
 p.write_text(s)
 p=dst/'guest_swap_kernel.h';s=p.read_text()
 s=R(s,'struct typed_work {','struct typed_work {\n    struct ep_plan io_claim;')
 i=s.index('        unsigned int proof_runs=0;');j=s.index('    }\n    rc=audit(sb,w,epoch+1,',i)
 query='rntfs_lab_cached_alloc_piece(mnt->parser,future,i*B,mnt->profile->logical[0],&phys,&span)' if base is tail_gate else 'rntfs_map_direct_span(mnt->parser,future,i*B,B,&phys,&span)'
 assert query in s[i:j]
 s=s[:i]+'''        struct ep_plan *p=&w->io_claim;size_t a;
        rc=ep_compile(mnt,w->next,bdev_nr_bytes(sb->s_bdev)/B,p);if(rc)goto out;
        for(a=0;a<p->used;a++){
            const struct fragment_span *q=&p->span[a];i=q->vcn;
            rc='''+query+''';
            if(rc!=1||phys!=q->lcn*B||span!=q->pages*(u64)B){rc=-EUCLEAN;goto out;}
        }
'''+s[j:]
 if base is tail_gate:
  s=R(s,'u64 dest=rphys(mnt,w->next,PS_N-1)','u64 dest=ep_byte(&w->io_claim,PS_N-1)')
 s=R(s,'rc=wf_data(sb,w->next,batch)','rc=wf_data(sb,w->next,&w->io_claim,batch)')
 # A completed submission no longer needs compiled addresses; the pending
 # HOME worker needs the certified FILE images rather than an old I/O plan.
 s=R(s,'    pr_info("RANGE_DATA pages=', '    memset(&w->io_claim,0,sizeof(w->io_claim));\n    pr_info("RANGE_DATA pages=')
 p.write_text(s)
class Partial:
 fw=fw;rg=rg
 wire=staticmethod(tail_gate.wire);prep=staticmethod(tail_gate.prep)
 @staticmethod
 def build(dst):build(dst,tail_gate)
if __name__=='__main__':
 import sys
 if sys.argv[1:]==['aligned']:
  import stamped_positive;stamped_positive.run(sys.modules[__name__])
 elif sys.argv[1:]==['eof']:
  import tail_exact;tail_exact.run(Partial)
 elif sys.argv[1:]==['profile']:
  import commit_profile;commit_profile.run(sys.modules[__name__])
 else:raise SystemExit('Specify aligned, eof or profile (fresh regular images only).')
