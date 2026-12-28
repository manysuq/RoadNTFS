#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""8-MiB extent completion wave, based on the existing #46 S backend."""
import wide
import extent_io
def build(dst):
    extent_io.build(dst,base=wide)
    p=dst/'pool_map.h';s=p.read_text()
    def one(a,b):
        nonlocal s
        assert s.count(a)==1,(a,s.count(a));s=s.replace(a,b)
    one('#define EW_PAGES 256u','#define EW_PAGES 2048u')
    one('struct ew_work {','''struct ew_order {u64 physical;u16 slot;};
static int ew_cmp(const void *a,const void *b)
{
 const struct ew_order *x=a,*y=b;
 return x->physical<y->physical?-1:x->physical>y->physical?1:0;
}
struct ew_work {''')
    one(' u16 order[EW_PAGES];',' struct ew_order order[EW_PAGES];')
    one('static bool extent_submit=true;','static bool extent_submit;')
    one('  w->phys[i]=p;j=i;while(j&&w->phys[w->order[j-1]]>p){w->order[j]=w->order[j-1];j--;}\n  if(j&&w->phys[w->order[j-1]]==p)goto out;\n  w->order[j]=i;', '''  w->phys[i]=p;w->order[i]=(struct ew_order){p,(u16)i};''')
    one(' for(i=0;i<n;i++){\n  struct buffer_head *bh=sb_getblk',''' sort(w->order,n,sizeof(w->order[0]),ew_cmp,NULL);
 for(i=1;i<n;i++)if(w->order[i-1].physical==w->order[i].physical)goto out;
 for(i=0;i<n;i++){
  struct buffer_head *bh=sb_getblk''')
    s=s.replace('w->bh[w->order[i]]','w->bh[w->order[i].slot]').replace('w->bh[w->order[--locked]]','w->bh[w->order[--locked].slot]')
    p.write_text(s)
