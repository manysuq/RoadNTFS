/* SPDX-License-Identifier: GPL-2.0-only
 * The publication has already admitted two complete native FILE records and
 * the complete old/new reciprocal ownership maps. Enqueue ONLY each COW
 * destination selected by that immutable view. No HOME/selector or DATA
 * durability barrier is moved; each submitted group must finish first.
 */
static bool wide_vector=true;
module_param(wide_vector,bool,0444);
static int rntfs_sliding_submit_data(struct super_block *sb,const u8 *next,
                              const struct rntfs_buffered_batch *batch)
{
    size_t i=0;
    while(i<batch->count){
        u64 phys[RNTFS_BUFFERED_MEMBER_PAGES];size_t j,n=wide_vector?
            min_t(size_t,batch->count-i,ARRAY_SIZE(phys)):1;
        for(j=0;j<n;j++){
            size_t v=folio_pos(batch->folios[i+j])/B;
            if(v>=PS_N)return -EUCLEAN;
            phys[j]=rphys(next,v);
            if(phys[j]==U64_MAX)return -EUCLEAN;
        }
        {int rc=rntfs_write_disk_blocks(sb,phys,n,batch->data+i*B);
         if(rc)return rc;}
        i+=n;
    }
    return 0;
}
