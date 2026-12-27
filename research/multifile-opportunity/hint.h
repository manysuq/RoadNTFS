/* SPDX-License-Identifier: GPL-2.0-only
 * Scheduling hints ONLY. No pointers to caller, VFS inode or dirty folio.
 * A collision, eviction or stale hint can change a short wait, never
 * admission, data contents, normal error propagation or a durable result. */
static bool cohort_adaptive;
module_param(cohort_adaptive,bool,0400);
static void co_hint_mark(struct inode *in)
{
    struct rntfs_sb *m=in->i_sb->s_fs_info;unsigned int slot=in->i_ino%ARRAY_SIZE(m->co_hints);
    if(!cohort_adaptive)return;
    spin_lock(&m->co_hint_lock);m->co_hints[slot].owner=in->i_ino;
    m->co_hints[slot].seq=in->i_generation;m->co_hints[slot].seen=jiffies;spin_unlock(&m->co_hint_lock);
}
static void co_hint_release(struct inode *in)
{
    struct rntfs_sb *m=in->i_sb->s_fs_info;unsigned int slot=in->i_ino%ARRAY_SIZE(m->co_hints);
    if(!cohort_adaptive||mapping_tagged(in->i_mapping,PAGECACHE_TAG_DIRTY)||
       mapping_tagged(in->i_mapping,PAGECACHE_TAG_WRITEBACK))return;
    spin_lock(&m->co_hint_lock);
    if(m->co_hints[slot].owner==in->i_ino && m->co_hints[slot].seq==in->i_generation)
        m->co_hints[slot].owner=0;
    spin_unlock(&m->co_hint_lock);
}
static bool co_hint_peer(struct inode *in)
{
    struct rntfs_sb *m=in->i_sb->s_fs_info;unsigned int j;bool eligible=false;
    spin_lock(&m->co_hint_lock);
    for(j=0;j<ARRAY_SIZE(m->co_hints);j++)if(m->co_hints[j].owner>=16&&
        m->co_hints[j].owner!=in->i_ino&&time_before(jiffies,m->co_hints[j].seen+HZ)){
        eligible=true;break;}
    spin_unlock(&m->co_hint_lock);return eligible;
}
