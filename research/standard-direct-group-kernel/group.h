/* SPDX-License-Identifier: GPL-2.0-only
 * Distinct synthetic explicit conditional NORMAL direct group adapter.
 * Exact V5 synchronous parent BIO mechanism + qualified live native FILE
 * derivation from current coherent home. No external raw/metadata writer.
 * Complete native proof at open group start and both sides of checked
 * fence; each ordinary request pre/post has exact live home/controls,
 * independent native and Rust map, target/bdev cache exclusion.
 * Optional full-every-request comparison arm, same cadence. */
static bool wg_state(const struct rntfs_sb *mnt,const struct inode *inode,bool pending)
{
    const struct wdio_group_work *g=mnt->direct_group;
    if(!g||mnt->write_failed||mnt->direct_pending!=pending)return false;
    if(!pending)return !g->active&&!g->requests&&!g->total_pages&&!g->touched_pages&&
        bitmap_empty(g->touched,WDIO_GROUP_PAGES)&&!mnt->direct_pin&&
        mnt->direct_seq==mnt->direct_durable&&g->serial==g->durable_serial;
    return g->active&&mnt->direct_pin==inode&&g->serial&&g->durable_serial==g->serial-1&&
        g->base_seq==mnt->direct_durable&&g->requests&&g->requests<=WDIO_GROUP_REQS&&
        g->base_seq<=U64_MAX-g->requests&&mnt->direct_seq==g->base_seq+g->requests&&
        g->total_pages>=g->requests&&g->total_pages<=WDIO_GROUP_PAGES&&
        g->touched_pages&&g->touched_pages<=g->total_pages&&g->touched_pages<=WDIO_GROUP_PAGES&&
        bitmap_weight(g->touched,WDIO_GROUP_PAGES)==g->touched_pages;
}
static int wg_live_home_control(struct inode *inode)
{
    struct super_block *sb=inode->i_sb;struct rntfs_sb *mnt=sb->s_fs_info;int rc;
    lockdep_assert_held(&mnt->direct_outer);lockdep_assert_held(&mnt->write_lock);
    if(!wdio_identity(inode)||typed_map(inode,0))return -EUCLEAN;
    rc=standard_home(sb,mnt->standard_work);if(rc)return rc;
    rc=standard_controls(sb,mnt->standard_work,false);if(rc)return rc;
    if(!wdio_identity(inode)||typed_map(inode,0))return -EUCLEAN;
    /* This deliberately does not claim a fresh full census. The caller
     * only uses it within a logical active qualified NORMAL group and
     * must additionally call wdio_prove (fresh live FILE + exact map)
     * before granting any submission or ordinary completion receipt. */
    mnt->group_bounded_home++;return 0;
}
static int wg_request_proof(struct inode *inode,bool opening)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;const struct wdio_group_work *g=mnt->direct_group;
    if(!opening&&(!g||!g->active||!g->serial||g->durable_serial!=g->serial-1||
       mnt->direct_pin!=inode||g->base_seq!=mnt->direct_durable))return -EUCLEAN;
    if(opening||!standard_direct_group_bounded)return wdio_full(inode);
    return wg_live_home_control(inode);
}
static int wg_phys_cmp(const void *a,const void *b)
{
    u64 x=*(const u64*)a,y=*(const u64*)b;
    return (x>y)-(x<y);
}
/* Full fence proof has already been checked. Obtain a fresh independent
 * live native FILE snapshot via the same qualified wdio_prove for one
 * touched view, then exact compare ALL touched pages against that same
 * fresh native basis, admitted C map and both Rust cached-vector
 * lookups under the shared immutable native state and writer lock.
 * No disk-supplied physical plan or remembered live certificate. */
static int wg_fence_map(struct inode *inode,struct wdio_plan *probe,bool compare)
{
    struct super_block *sb=inode->i_sb;struct rntfs_sb *mnt=sb->s_fs_info;
    struct wdio_group_work *g=mnt->direct_group;struct rntfs_file_data *d=inode->i_private;
    unsigned long first,page;unsigned int n=0;int rc;
    lockdep_assert_held(&mnt->direct_outer);lockdep_assert_held(&mnt->write_lock);
    if(!wg_state(mnt,inode,true)||!wdio_identity(inode))return -EUCLEAN;
    first=find_first_bit(g->touched,WDIO_GROUP_PAGES);if(first>=WDIO_GROUP_PAGES)return -EUCLEAN;
    probe->inode=inode;probe->bdev=sb->s_bdev;probe->start=(u64)first*B;probe->end=probe->start+B;probe->nr=1;
    rc=wdio_prove(probe,false);if(rc)return rc;
    for_each_set_bit(page,g->touched,WDIO_GROUP_PAGES){
        u64 at=(u64)page*B,p=rphys(mnt,mnt->range_side,page),fresh=0,live=0,left=0,other=0,span=0;
        if(n>=WDIO_GROUP_PAGES||!wdio_live_phys(&mnt->direct_live->basis,page,bdev_nr_bytes(probe->bdev),&fresh)||
           fresh!=p||!p||p==U64_MAX||p%B||p>bdev_nr_bytes(probe->bdev)-B)return -EUCLEAN;
        rc=standard_session_cached_piece(mnt,d,at,&live,&left);
        if(rc!=1||live!=p||left<B)return -EUCLEAN;
        rc=rntfs_map_direct_span(mnt->parser,d->parser,at,B,&other,&span);
        if(rc!=1||other!=p||span<B)return -EUCLEAN;
        if(compare){if(g->fence_map[page]!=p)return -EUCLEAN;}
        else{g->fence_map[page]=p;g->sorted[n]=p;}
        n++;
    }
    if(!n||n!=g->touched_pages)return -EUCLEAN;
    if(compare){if(g->sorted_nr!=n)return -EUCLEAN;}
    else{
        sort(g->sorted,n,sizeof(g->sorted[0]),wg_phys_cmp,NULL);
        for(first=1;first<n;first++)if(g->sorted[first]<=g->sorted[first-1])return -EUCLEAN;
        g->sorted_nr=n;
    }
    mnt->group_fence_maps++;mnt->group_fence_pages+=n;return 0;
}
/* Lease retained while checking the ENTIRE group's touched physical
 * range, not just its first probe. Only exact adjacent pages merge;
 * gaps never covered by inferred filecache absence. */
static bool wg_cache_valid(struct wdio_plan *probe,struct wdio_dev_lease *dev,struct wdio_group_work *g)
{
    unsigned int at=0,n=g->sorted_nr;u64 limit=bdev_nr_bytes(probe->bdev);
    if(!wdio_dev_valid(probe,dev)||!n||n!=g->touched_pages||n>WDIO_GROUP_PAGES||limit<B)return false;
    while(at<n){
        u64 first=g->sorted[at],end;unsigned int j=at+1;
        if(!first||first%B||first>limit-B||check_add_overflow(first,(u64)B,&end))return false;
        while(j<n&&g->sorted[j]==end){
            if(end>limit-B||check_add_overflow(end,(u64)B,&end))return false;
            j++;
        }
        if(end>limit||filemap_range_has_page(dev->mapping,first,end-1))return false;
        if(j<n&&g->sorted[j]<end)return false;
        at=j;
    }
    return true;
}
static ssize_t wdio_write(struct kiocb *iocb,struct iov_iter *from)
{
    struct inode *inode=file_inode(iocb->ki_filp);struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct wdio_plan *p;struct inode *drop=NULL;struct wdio_dev_lease dev={};struct wdio_group_work *g;
    size_t count=iov_iter_count(from);loff_t at=iocb->ki_pos;ssize_t rc;unsigned int noio,i;bool opening;
    if(!standard_direct_group||!is_sync_kiocb(iocb)||!user_backed_iter(from)||iov_iter_rw(from)!=WRITE||
       !(iocb->ki_flags&IOCB_DIRECT)||(iocb->ki_flags&~(IOCB_WRITE|IOCB_DIRECT))||iocb_is_dsync(iocb)||
       iocb->private||iocb->ki_write_stream||!(iocb->ki_filp->f_mode&FMODE_WRITE))return -EOPNOTSUPP;
    if(at<0||at%B||count%B||count>WDIO_PAGES*B||(iov_iter_alignment(from)&(B-1)))return -EINVAL;
    if(!count)return 0;
    p=kzalloc(sizeof(*p),GFP_NOFS);if(!p)return -ENOMEM;
    spin_lock_init(&p->hook_lock);init_waitqueue_head(&p->hook_wait);
    inode_lock(inode);mutex_lock(&mnt->direct_outer);
    rc=generic_write_checks(iocb,from);
    if(rc<0||rc!=count||iocb->ki_pos!=at||iov_iter_count(from)!=count){if(rc>=0)rc=-EINVAL;goto outer;}
    mutex_lock(&mnt->write_lock);g=mnt->direct_group;
    if(mnt->write_failed){rc=-EIO;goto out;}
    if(!mnt->profile||inode->i_ino!=mnt->profile->id[0]||at>=i_size_read(inode)||count>i_size_read(inode)-at){rc=-EOPNOTSUPP;goto out;}
    opening=!mnt->direct_pending;
    if(!wg_state(mnt,inode,!opening)||!wdio_identity(inode)||mnt->direct_seq==U64_MAX){rc=-EUCLEAN;goto fail;}
    if(!opening&&(g->requests>=WDIO_GROUP_REQS||count/B>WDIO_GROUP_PAGES-g->total_pages)){
        rc=-EBUSY;mnt->group_cap_rejects++;goto out;
    }
    if(opening&&g->serial==U64_MAX){rc=-EUCLEAN;goto fail;}
    rc=wg_request_proof(inode,opening);if(rc)goto fail;
    p->inode=inode;p->bdev=inode->i_sb->s_bdev;p->start=at;p->end=at+count;p->nr=count/B;
    rc=wdio_prove(p,false);if(rc)goto fail;
    if(opening){
        mnt->direct_pin=igrab(inode);if(!mnt->direct_pin){rc=-ESTALE;goto fail;}
        g->active=true;g->serial++;g->base_seq=mnt->direct_seq;g->sorted_nr=0;mnt->group_started++;
    }
    rc=wdio_dev_hold(p,&dev);if(rc){wdio_dev_drop(&dev);goto fail;}
    mnt->direct_cache_pre++;
    mutex_unlock(&mnt->write_lock);
    noio=memalloc_noio_save();
    rc=iomap_dio_rw(iocb,from,&wdio_ops,&wdio_hook_ops,IOMAP_DIO_FORCE_WAIT|IOMAP_DIO_FSBLOCK_ALIGNED|IOMAP_DIO_OVERWRITE_ONLY,p,0);
    memalloc_noio_restore(noio);
    rc=wdio_hook_finish(p,rc);
    if(!wdio_dev_valid(p,&dev))rc=-EUCLEAN;else mnt->direct_cache_post++;
    wdio_dev_drop(&dev);
    mutex_lock(&mnt->write_lock);
    if(wg_request_proof(inode,false)||wdio_prove(p,true))rc=-EUCLEAN;
    if(rc==-ENOTBLK)rc=-EOPNOTSUPP;
    if(rc>=0&&(rc!=count||iocb->ki_pos!=p->end))rc=-EIO;
    if(rc<0)goto fail;
    if(!g->active||mnt->direct_pin!=inode||g->requests>=WDIO_GROUP_REQS||p->nr>WDIO_GROUP_PAGES-g->total_pages||
       g->base_seq>U64_MAX-g->requests||mnt->direct_seq!=g->base_seq+g->requests||mnt->direct_pending!=!opening){rc=-EUCLEAN;goto fail;}
    for(i=0;i<p->nr;i++){
        u64 page=p->start/B+i;
        if(page>=WDIO_GROUP_PAGES){rc=-EUCLEAN;goto fail;}
        if(!test_and_set_bit(page,g->touched))g->touched_pages++;
    }
    g->requests++;g->total_pages+=p->nr;mnt->direct_pending=true;mnt->direct_seq++;
    mnt->direct_completed++;mnt->direct_bytes+=count;
    mnt->group_peak_requests=max_t(u64,mnt->group_peak_requests,g->requests);
    mnt->group_peak_pages=max_t(u64,mnt->group_peak_pages,g->total_pages);
    mnt->group_peak_touched=max_t(u64,mnt->group_peak_touched,g->touched_pages);
    /* Acceptance only; do not make a durable claim before checked fence. */
    goto out;
fail:
    wdio_fail(mnt,inode,rc);
    /* Preserve prior pending receipt/owner until terminal close. If
     * opening never accepted a request there is no pending group ACK. */
    if(!mnt->direct_pending){drop=mnt->direct_pin;mnt->direct_pin=NULL;}
out:
    mutex_unlock(&mnt->write_lock);if(drop)iput(drop);
outer:
    mutex_unlock(&mnt->direct_outer);inode_unlock(inode);kfree(p);return rc;
}
static int wdio_fence_locked(struct rntfs_sb *mnt,struct inode **drop,bool explicit)
{
    struct inode *inode=mnt->direct_pin;struct wdio_group_work *g=mnt->direct_group;
    struct wdio_plan *p;struct wdio_dev_lease dev={};int rc;unsigned int noio;
    lockdep_assert_held(&mnt->direct_outer);lockdep_assert_held(&mnt->write_lock);
    if(mnt->write_failed)return -EIO;
    if(!mnt->direct_pending){
        if(!wg_state(mnt,NULL,false)){rntfs_latch_write_failed_locked(mnt);return -EUCLEAN;}
        return 0;
    }
    if(!inode||!mnt->direct_ready||!wg_state(mnt,inode,true)){rntfs_latch_write_failed_locked(mnt);return -EUCLEAN;}
    p=kzalloc(sizeof(*p),GFP_NOFS);if(!p){rc=-ENOMEM;goto fail_nop;}
    rc=wdio_full(inode);if(rc)goto fail;
    rc=wg_fence_map(inode,p,false);if(rc)goto fail;
    rc=wdio_dev_hold(p,&dev);if(rc){mnt->group_fence_probe_rejects++;wdio_dev_drop(&dev);goto fail;}
    if(!wg_cache_valid(p,&dev,g)){mnt->group_fence_range_rejects++;wdio_dev_drop(&dev);rc=-EOPNOTSUPP;goto fail;}
    mnt->group_fence_cache_pre++;
    mnt->direct_flush_attempts++;noio=memalloc_noio_save();rc=blkdev_issue_flush(p->bdev);memalloc_noio_restore(noio);
    if(!wg_cache_valid(p,&dev,g))rc=-EUCLEAN;else mnt->group_fence_cache_post++;
    wdio_dev_drop(&dev);if(rc)goto fail;
    rc=wdio_full(inode);if(rc)goto fail;
    rc=wg_fence_map(inode,p,true);if(rc)goto fail;
    if(!wg_state(mnt,inode,true)){rc=-EUCLEAN;goto fail;}
    /* Every ordinary receipt in this group was covered by this actual
     * fence and the independent postproof; only now publish. */
    mnt->direct_fences++;if(explicit)mnt->direct_acks++;else mnt->direct_implicit++;
    mnt->direct_durable=mnt->direct_seq;g->durable_serial=g->serial;
    mnt->direct_pending=false;g->active=false;g->requests=0;g->total_pages=0;g->touched_pages=0;g->sorted_nr=0;
    bitmap_zero(g->touched,WDIO_GROUP_PAGES);*drop=inode;mnt->direct_pin=NULL;kfree(p);return 0;
fail:
    kfree(p);
fail_nop:
    wdio_fail(mnt,inode,rc);return rc;
}
