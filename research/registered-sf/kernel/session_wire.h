/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated S-only session format. Each candidate is anchored to the fixture
 * and is canonical across every byte. Never use a supplied disk pointer.
 * Header slots 0/1,2/3. Manifest slots 4/5,6/7. Each is a full 4KiB page.
 */
struct ss_rec { u64 serial,gen,base_epoch,base_serial,layout,prior_layout,base_layout; u32 sum,base_tag,whole,prev_tag,checked_tag,kind,first,old_crc,wal_crc,fixed_count,packed_bytes,packed_crc; u8 prior[RMASK],next[RMASK],base_mask[RMASK]; };
static u64 ss_off(const struct en_state *enp,unsigned int h,int i){return SWAP_CTL+(h==2?8+i:h?i:4+i)*B;}
static void ss_wire(const struct en_state *enp,u8 *p,unsigned int head,const struct ss_rec *r)
{
    memset(p,0,B);memcpy(p,head==2?"RTL5CK01":head?"RTL5HD01":"RTL5MD01",8);
    memcpy(p+8,swap_cookie,32);put_unaligned_le64(r->serial,p+40);
    put_unaligned_le64(r->gen,p+48);
    put_unaligned_le64(r->layout,p+1648);
    put_unaligned_le32(r->sum,p+56);memcpy(p+64+RMASK,r->next,RMASK);
    if(!head){
        memcpy(p+64,r->prior,RMASK);put_unaligned_le64(r->base_epoch,p+1088);
        put_unaligned_le64(r->base_serial,p+1096);put_unaligned_le32(r->base_tag,p+1104);
        put_unaligned_le32(r->whole,p+1108);put_unaligned_le32(r->prev_tag,p+1112);
        memcpy(p+1120,r->base_mask,RMASK);
        put_unaligned_le32(r->kind,p+1116);put_unaligned_le32(r->first,p+1632);
        put_unaligned_le32(r->old_crc,p+1636);put_unaligned_le32(r->wal_crc,p+1640);put_unaligned_le32(r->fixed_count,p+1644);
        put_unaligned_le64(r->prior_layout,p+1656);put_unaligned_le64(r->base_layout,p+1664);
        put_unaligned_le32(r->packed_bytes,p+1672);put_unaligned_le32(r->packed_crc,p+1676);
    }
    put_unaligned_le32(typed_crc(p,B-4),p+B-4);
}
static bool ss_order(unsigned int head,const struct ss_rec *lo,const struct ss_rec *hi)
{
    if(hi->gen<lo->gen||hi->layout<lo->layout||hi->layout-lo->layout>hi->gen-lo->gen||
       (hi->layout==lo->layout&&memcmp(lo->next,hi->next,496)))return false;
    if(head==2)return hi->serial==lo->serial+1&&hi->gen>lo->gen;
    if(head){
        if(lo->serial+1!=hi->serial)return false;
        /* OPEN after CLOSED shares exactly the same base. CLOSED after
         * OPEN can advance arbitrarily but cannot go backwards. */
        if(lo->gen==hi->gen)return lo->sum==hi->sum&&!memcmp(lo->next,hi->next,RMASK);
        return !(hi->serial&1)&&lo->gen<hi->gen;
    }
    return lo->gen+1==hi->gen&&lo->serial<=hi->serial&&hi->prev_tag==(lo->gen?lo->checked_tag:0)&&
           hi->prior_layout==lo->layout&&!memcmp(lo->next,hi->prior,RMASK);
}
static int ss_decode(const struct en_state *enp,const u8 *p,u8 *canonical,unsigned int head,int slot,struct ss_rec *r)
{
    if(!memchr_inv(p,0,B))return 0;
    /* This first prototype explicitly refuses any noncanonical replica.
     * It never guesses an older generation from a damaged nonempty slot.
     * Unavailable writes are safe, not a claimed erasure recovery. */
    if(memcmp(p,head==2?"RTL5CK01":head?"RTL5HD01":"RTL5MD01",8)||memcmp(p+8,swap_cookie,32)||
       typed_crc(p,B-4)!=get_unaligned_le32(p+B-4))return -EUCLEAN;
    memset(r,0,sizeof(*r));r->serial=get_unaligned_le64(p+40);r->gen=get_unaligned_le64(p+48);
    if(r->gen>LIMIT_EPOCH||r->serial>2*LIMIT_EPOCH||
       ((head?r->serial:r->gen)&1)!=(u64)(slot/2))return -EUCLEAN;
    r->sum=get_unaligned_le32(p+56);memcpy(r->next,p+64+RMASK,RMASK);
    r->checked_tag=get_unaligned_le32(p+B-4);
    r->layout=get_unaligned_le64(p+1648);
    if(r->layout>r->gen||(!r->layout&&memchr_inv(r->next,0,496)))return -EUCLEAN;
    if(head){
        if(head==2&&((!r->serial)!=(!r->gen)||r->serial>r->gen))return -EUCLEAN;
        if((!r->serial&&r->gen)||(!r->gen&&(r->sum||memchr_inv(r->next,0,RMASK))))return -EUCLEAN;
    }else{
        memcpy(r->prior,p+64,RMASK);r->base_epoch=get_unaligned_le64(p+1088);
        r->base_serial=get_unaligned_le64(p+1096);r->base_tag=get_unaligned_le32(p+1104);
        r->whole=get_unaligned_le32(p+1108);r->prev_tag=get_unaligned_le32(p+1112);memcpy(r->base_mask,p+1120,RMASK);
        r->kind=get_unaligned_le32(p+1116);r->first=get_unaligned_le32(p+1632);
        r->old_crc=get_unaligned_le32(p+1636);r->wal_crc=get_unaligned_le32(p+1640);r->fixed_count=get_unaligned_le32(p+1644);
        r->prior_layout=get_unaligned_le64(p+1656);r->base_layout=get_unaligned_le64(p+1664);
        r->packed_bytes=get_unaligned_le32(p+1672);r->packed_crc=get_unaligned_le32(p+1676);
        if((r->gen&&r->base_epoch>=r->gen)||r->base_serial>r->base_epoch||
           ((!r->base_epoch)!=(!r->base_serial))||r->gen-r->base_epoch>32||
           (!r->base_epoch&&(r->base_tag||memchr_inv(r->base_mask,0,RMASK)))||
           (!r->gen&&(r->base_epoch||r->base_serial||r->whole||r->prev_tag)))return -EUCLEAN;
        if(!r->gen){
            if(r->serial||r->sum||memchr_inv(r->next,0,RMASK)||memchr_inv(r->prior,0,RMASK))return -EUCLEAN;
        }else if(!(r->serial&1))return -EUCLEAN;
        if(r->kind>3||(!r->kind&&(r->first||r->old_crc||r->wal_crc||r->fixed_count))||
           (r->kind!=3&&(r->packed_bytes||r->packed_crc)))return -EUCLEAN;
        /* Layout counts only actual accepted S decisions. A zero layout
         * still means the exact immutable native coordinates. F advances
         * content and SI but cannot advance or substitute a layout. */
        if(!r->gen){
            if(r->prior_layout||r->base_layout||r->layout)return -EUCLEAN;
        }else if(r->prior_layout>=r->gen||r->base_layout>r->base_epoch||
            r->base_layout>r->prior_layout||r->layout!=r->prior_layout+!r->kind||
            r->prior_layout-r->base_layout>r->gen-1-r->base_epoch||
            (!r->prior_layout&&memchr_inv(r->prior,0,496))||
            (!r->base_layout&&memchr_inv(r->base_mask,0,496))||
            (r->base_layout==r->prior_layout&&memcmp(r->base_mask,r->prior,496))||
            (r->base_epoch==r->gen-1&&memcmp(r->base_mask,r->prior,RMASK)))return -EUCLEAN;
        /* Kind 2 is a bounded fixed pipeline. All uncheckpointed
         * generations have the same physical layout. Older readers fail
         * closed on this distinct kind. */
        if(r->kind>=2&&(r->base_layout!=r->layout||
           memcmp(r->base_mask,r->prior,496)))return -EUCLEAN;
        if(r->kind){
            u64 a=get_unaligned_le64(r->prior+496),b=get_unaligned_le64(r->next+496);
            /* F4 keeps its exact native coordinate schedule. Content
             * stamps may advance independently, or retain newer stamps. */
            if(!r->gen||r->first>=enp->tp||!r->fixed_count||r->fixed_count>JOINT_FIXED_MAX||
               r->fixed_count>enp->tp-r->first||memcmp(r->prior,r->next,496)||
               !b||b<a||(b==a&&memcmp(r->prior+504,r->next+504,8)))return -EUCLEAN;
            /* Validate the exact bounded storage prefix before any read.
             * The Rust canonical codec will check the internal extent,
             * all dictionary references, padding, and logical length. */
            if(r->kind==3&&(r->packed_bytes<16||
               r->packed_bytes>(2*r->fixed_count-1)*B))return -EUCLEAN;
        }
    }
    if(!ps_valid(enp,r->next)||(!head&&(!ps_valid(enp,r->prior)||!ps_valid(enp,r->base_mask)||
        (r->gen&&!r->kind&&!ps_relation(enp,r->prior,r->next)))))return -EUCLEAN;
    ss_wire(enp,canonical,head,r);return memcmp(canonical,p,B)?-EUCLEAN:1;
}
static int ss_select(struct super_block *sb,struct typed_work *w,unsigned int h,struct ss_rec *out)
{
 const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;

    struct ss_rec *v=kvcalloc(4,sizeof(*v),GFP_NOFS);
    bool ok[4]={};int i,j,which=-1,rc=-ENOMEM;
    if(!v)return rc;
    for(i=0;i<4;i++){
        rc=rntfs_read_disk(sb,ss_off(enp,h,i),w->a,B);if(rc)goto done;
        rc=ss_decode(enp,w->a,w->b,h,i,v+i);if(rc<0)goto done;
        if(!rc)continue;
        ok[i]=true;
        if(which<0||(h?v[i].serial:v[i].gen)>(h?v[which].serial:v[which].gen))which=i;
    }
    if(which<0){rc=-EUCLEAN;goto done;}
    for(i=0;i<4;i++)if(ok[i]){
        u64 a=h?v[i].serial:v[i].gen;bool predecessor=false;
        for(j=0;j<4;j++)if(ok[j]){
            u64 b=h?v[j].serial:v[j].gen;
            if((a==b&&memcmp(v+i,v+j,sizeof(*v)))||(b>a&&b-a>2)||
               (b==a+1&&!ss_order(h,v+i,v+j))){rc=-EUCLEAN;goto done;}
            if(b+1==a)predecessor=true;
        }
        if(i==which&&a&&!predecessor){rc=-EUCLEAN;goto done;}
    }
    *out=v[which];rc=0;
done:kvfree(v);return rc;
}
static int ss_publish(struct super_block *sb,struct typed_work *w,unsigned int header,const struct ss_rec *r)
{
 const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;

    const u64 p=ss_off(enp,header,2*((header?r->serial:r->gen)&1));
    int rc;ss_wire(enp,w->a,header,r);
    rc=rntfs_write_disk_raw(sb,p,w->a,B);if(rc)return rc;
    rc=rntfs_write_disk_raw(sb,p+B,w->a,B);if(rc)return rc;
    return fence(sb);
}
static int ss_replicate(struct super_block *sb,struct typed_work *w,unsigned int header,const struct ss_rec *r)
{
 const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;

    int i,rc,n=0;bool ok[2];u64 p=ss_off(enp,header,2*((header?r->serial:r->gen)&1));
    ss_wire(enp,w->b,header,r);
    for(i=0;i<2;i++){
        rc=rntfs_read_disk(sb,p+i*B,w->a,B);if(rc)return rc;
        ok[i]=!memcmp(w->a,w->b,B);n+=ok[i];
    }
    if(!n)return -EUCLEAN;
    if(n==2)return 0;
    rc=rntfs_write_disk_raw(sb,p+(ok[0]?B:0),w->b,B);if(rc)return rc;
    return fence(sb);
}
