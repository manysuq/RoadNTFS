/* SPDX-License-Identifier: GPL-2.0-only
 * Separate conditional synthetic WRITE-only iomap parent-BIO proof.
 * Include after the unchanged private wdio_plan and exact mapping proof.
 */
static u32 wh_mask(unsigned int first,unsigned int n)
{
    return n==32?U32_MAX:((1U<<n)-1)<<first;
}
static void wdio_hook_end(struct bio *bio)
{
    struct wdio_slot *s=bio->bi_private;
    struct wdio_plan *p=s->plan;
    struct rntfs_sb *mnt=p->inode->i_sb->s_fs_info;
    bio_end_io_t *end=s->old_end;
    void *priv=s->old_private;
    unsigned long irq;bool wake;
    spin_lock_irqsave(&p->hook_lock,irq);
    /* Actual kernel ownership: one callback per submitted parent. Never
     * invoke the original iomap callback twice if our bookkeeping disagrees. */
    if(unlikely(s->done||s->bio!=bio||!p->inflight)){
        p->protocol=true;spin_unlock_irqrestore(&p->hook_lock,irq);
        atomic64_inc(&mnt->wh_protocol);return;
    }
    s->done=true;p->inflight--;p->callbacks++;
    if(bio->bi_status){p->io_error=true;atomic64_inc(&mnt->wh_errors);}
    else p->finished|=s->mask;
    atomic64_inc(&mnt->wh_callbacks);wake=p->waiting&&!p->inflight;
    spin_unlock_irqrestore(&p->hook_lock,irq);
    if(wake)wake_up_all(&p->hook_wait);
    /* Restore exactly the core's saved context. Core may drop the last
     * reference, wake the caller and free this BIO. No slot, plan, bio
     * or mount access is allowed after this call. */
    bio->bi_private=priv;bio->bi_end_io=end;
    end(bio);
}
static void wdio_hook_submit(const struct iomap_iter *iter,struct bio *bio,loff_t file_offset)
{
    struct wdio_plan *p=iter->private;
    struct rntfs_sb *mnt=iter->inode->i_sb->s_fs_info;
    struct wdio_slot *slot;
    unsigned long irq;
    unsigned int n,first,i;
    u64 disk,bytes=bio->bi_iter.bi_size;
    u32 pages;

    /* The core supplied its own parent completion and incremented its
     * reference before calling submit_io (the callback returns void).
     * On refusal leave that context untouched and complete as IOERR,
     * never send an invalid BIO to the lower block stack. */
    /* Exact v7.3.8 bio_alloc_bioset adds REQ_ALLOC_CACHE for allocator
     * recycling only; preserve it unmodified. No FUA, PREFLUSH, META,
     * ATOMIC, POLLED, INTEGRITY or any other operation flags. */
    if(!p||p->inode!=iter->inode||p->bdev!=bio->bi_bdev||p->bdev!=iter->inode->i_sb->s_bdev||
       sb_rdonly(iter->inode->i_sb)||bdev_read_only(p->bdev)||iter->flags!=(IOMAP_DIRECT|IOMAP_WRITE|IOMAP_OVERWRITE_ONLY)||
       bio_op(bio)!=REQ_OP_WRITE||(bio->bi_opf&~(REQ_OP_MASK|REQ_SYNC|REQ_IDLE|REQ_ALLOC_CACHE))||bio->bi_status||
       iter->iomap.type!=IOMAP_MAPPED||iter->iomap.flags||iter->iomap.bdev!=p->bdev||
       bio_has_crypt_ctx(bio)||!bio->bi_private||bio->bi_end_io!=iomap_dio_bio_end_io||
       !bytes||bytes%B||bytes>WDIO_PAGES*B||file_offset<0||file_offset%B||
       bio->bi_iter.bi_sector>bdev_nr_bytes(p->bdev)>>SECTOR_SHIFT){
        pr_err("DIRECT_G1_HOOK refusal opf=%x mapflags=%x maptype=%u iterflags=%x status=%u bytes=%llu\n",(__force unsigned int)bio->bi_opf,iter->iomap.flags,iter->iomap.type,iter->flags,bio->bi_status,bytes);
        if(p){spin_lock_irqsave(&p->hook_lock,irq);p->protocol=true;spin_unlock_irqrestore(&p->hook_lock,irq);}
        atomic64_inc(&mnt->wh_rejected);bio_io_error(bio);return;
    }
    disk=(u64)bio->bi_iter.bi_sector<<SECTOR_SHIFT;n=bytes/B;
    spin_lock_irqsave(&p->hook_lock,irq);
    first=p->next_page;
    if(p->protocol||p->io_error||READ_ONCE(mnt->write_failed)){
        /* An ordinary completion can fail concurrently with core submit.
         * Refuse further lower I/O, but don't relabel a real EIO protocol corruption. */
        atomic64_inc(&mnt->wh_cancelled);spin_unlock_irqrestore(&p->hook_lock,irq);bio_io_error(bio);return;
    }
    if(p->slots>=WDIO_PAGES||first>=p->nr||n>p->nr-first||file_offset!=p->start+(u64)first*B||
       disk%B||disk>bdev_nr_bytes(p->bdev)-bytes)goto reject;
    for(i=0;i<n;i++){
        u64 expected=p->physical[first+i];
#ifdef RNTFS_TEST_WDIO_HOOK_POISON
        /* Scratch-only refusal: never alter submitted BIO. */
        if(file_offset==1500ULL*B&&i==0)expected+=B;
#endif
        if(expected!=disk+(u64)i*B)goto reject;
    }
    pages=wh_mask(first,n);
    if(p->submitted&pages)goto reject;
    slot=&p->slot[p->slots++];slot->plan=p;slot->bio=bio;slot->old_private=bio->bi_private;
    slot->old_end=bio->bi_end_io;slot->mask=pages;slot->bytes=bytes;
    p->submitted|=pages;p->next_page+=n;p->inflight++;
    atomic64_inc(&mnt->wh_submitted);atomic64_add(n,&mnt->wh_pages);
    bio->bi_private=slot;bio->bi_end_io=wdio_hook_end;
    spin_unlock_irqrestore(&p->hook_lock,irq);
    /* Same normal kernel transport as iomap, no alternative writer. */
    blk_crypto_submit_bio(bio);
    return;
reject:
    pr_err("DIRECT_G1_HOOK coverage refusal page=%u pages=%u\n",first,n);
    p->protocol=true;atomic64_inc(&mnt->wh_rejected);
    spin_unlock_irqrestore(&p->hook_lock,irq);bio_io_error(bio);
}
static const struct iomap_dio_ops wdio_hook_ops={.submit_io=wdio_hook_submit};
static ssize_t wdio_hook_finish(struct wdio_plan *p,ssize_t rc)
{
    struct rntfs_sb *mnt=p->inode->i_sb->s_fs_info;
    unsigned long irq;
    unsigned int j;
    u32 all;
    bool bad;
    /* is_sync_kiocb + FORCE_WAIT: exact kernel core returns only after
     * all original callbacks dropped their references. If internal
     * accounting disagrees, latch and do not claim a positive write. */
    spin_lock_irqsave(&p->hook_lock,irq);
    /* Forced synchronous core completion must already have drained every
     * actual BIO. On an unexpected lifetime anomaly fail closed but do not
     * free a still-referenced plan; independently wait for callback state
     * and inode DIO completion before allowing release. */
    if(unlikely(p->inflight)){
        p->protocol=true;p->waiting=true;atomic64_inc(&mnt->wh_wait_anomaly);
        spin_unlock_irqrestore(&p->hook_lock,irq);
        wait_event(p->hook_wait,!READ_ONCE(p->inflight));
        inode_dio_wait(p->inode);
        spin_lock_irqsave(&p->hook_lock,irq);p->waiting=false;
    }
    all=p->next_page&&p->next_page<=WDIO_PAGES?wh_mask(0,p->next_page):0;
    bad=p->protocol||p->inflight||p->callbacks!=p->slots||p->submitted!=all||
        (p->finished&~p->submitted)||p->next_page>p->nr||p->slots>WDIO_PAGES;
    for(j=0;j<min_t(unsigned int,p->slots,WDIO_PAGES);j++)if(!p->slot[j].done)bad=true;
    if(rc>0&&(p->io_error||p->next_page!=p->nr||p->finished!=p->submitted||rc!=p->end-p->start))bad=true;
    if(p->io_error&&rc>=0)rc=-EIO;
    if(rc==-EFAULT&&!p->io_error&&!p->protocol&&p->next_page<p->nr)atomic64_inc(&mnt->wh_user_partial);
    if(bad){atomic64_inc(&mnt->wh_protocol);rc=-EUCLEAN;}
    atomic64_inc(&mnt->wh_post);
    spin_unlock_irqrestore(&p->hook_lock,irq);
    return rc;
}
