/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated S-only session format. Each candidate is anchored to the fixture
 * and is canonical across every byte. Never use a supplied disk pointer.
 * Header slots 0/1,2/3. Manifest slots 4/5,6/7. Each is a full 4KiB page.
 */
struct ss_rec { u64 serial,gen; u32 sum; u8 prior[RMASK],next[RMASK]; };
static u64 ss_off(bool h,int i){return SWAP_CTL+(h?i:4+i)*B;}
static void ss_wire(u8 *p,bool head,const struct ss_rec *r)
{
    memset(p,0,B);memcpy(p,head?"RNSSHD01":"RNSSMF01",8);
    memcpy(p+8,swap_cookie,32);put_unaligned_le64(r->serial,p+40);
    put_unaligned_le64(r->gen,p+48);
    put_unaligned_le32(r->sum,p+56);memcpy(p+64+RMASK,r->next,RMASK);
    if(!head)memcpy(p+64,r->prior,RMASK);
    put_unaligned_le32(typed_crc(p,B-4),p+B-4);
}
static bool ss_order(bool head,const struct ss_rec *lo,const struct ss_rec *hi)
{
    if(head){
        if(lo->serial+1!=hi->serial)return false;
        /* OPEN after CLOSED shares exactly the same base. CLOSED after
         * OPEN can advance arbitrarily but cannot go backwards. */
        if(lo->gen==hi->gen)return lo->sum==hi->sum&&!memcmp(lo->next,hi->next,RMASK);
        return !(hi->serial&1)&&lo->gen<hi->gen;
    }
    return lo->gen+1==hi->gen&&lo->serial<=hi->serial&&
           !memcmp(lo->next,hi->prior,RMASK);
}
static int ss_decode(const u8 *p,u8 *canonical,bool head,int slot,struct ss_rec *r)
{
    if(!memchr_inv(p,0,B))return 0;
    /* This first prototype explicitly refuses any noncanonical replica.
     * It never guesses an older generation from a damaged nonempty slot.
     * Unavailable writes are safe, not a claimed erasure recovery. */
    if(memcmp(p,head?"RNSSHD01":"RNSSMF01",8)||memcmp(p+8,swap_cookie,32)||
       typed_crc(p,B-4)!=get_unaligned_le32(p+B-4))return -EUCLEAN;
    memset(r,0,sizeof(*r));r->serial=get_unaligned_le64(p+40);r->gen=get_unaligned_le64(p+48);
    if(r->gen>LIMIT_EPOCH||r->serial>2*LIMIT_EPOCH||
       ((head?r->serial:r->gen)&1)!=(u64)(slot/2))return -EUCLEAN;
    r->sum=get_unaligned_le32(p+56);memcpy(r->next,p+64+RMASK,RMASK);
    if(head){
        if((!r->serial&&r->gen)||(!r->gen&&(r->sum||memchr_inv(r->next,0,RMASK))))return -EUCLEAN;
    }else{
        memcpy(r->prior,p+64,RMASK);
        if(!r->gen){
            if(r->serial||r->sum||memchr_inv(r->next,0,RMASK)||memchr_inv(r->prior,0,RMASK))return -EUCLEAN;
        }else if(!(r->serial&1)||!memcmp(r->prior,r->next,RMASK))return -EUCLEAN;
    }
    ss_wire(canonical,head,r);return memcmp(canonical,p,B)?-EUCLEAN:1;
}
static int ss_select(struct super_block *sb,struct typed_work *w,bool h,struct ss_rec *out)
{
    struct ss_rec *v=kvcalloc(4,sizeof(*v),GFP_NOFS);
    bool ok[4]={};int i,j,which=-1,rc=-ENOMEM;
    if(!v)return rc;
    for(i=0;i<4;i++){
        rc=rntfs_read_disk(sb,ss_off(h,i),w->a,B);if(rc)goto done;
        rc=ss_decode(w->a,w->b,h,i,v+i);if(rc<0)goto done;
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
static int ss_publish(struct super_block *sb,struct typed_work *w,bool header,const struct ss_rec *r)
{
    const u64 p=ss_off(header,2*((header?r->serial:r->gen)&1));
    int rc;ss_wire(w->a,header,r);
    rc=rntfs_write_disk_raw(sb,p,w->a,B);if(rc)return rc;
    rc=rntfs_write_disk_raw(sb,p+B,w->a,B);if(rc)return rc;
    return fence(sb);
}
static int ss_replicate(struct super_block *sb,struct typed_work *w,bool header,const struct ss_rec *r)
{
    int i,rc,n=0;bool ok[2];u64 p=ss_off(header,2*((header?r->serial:r->gen)&1));
    ss_wire(w->b,header,r);
    for(i=0;i<2;i++){
        rc=rntfs_read_disk(sb,p+i*B,w->a,B);if(rc)return rc;
        ok[i]=!memcmp(w->a,w->b,B);n+=ok[i];
    }
    if(!n)return -EUCLEAN;
    if(n==2)return 0;
    rc=rntfs_write_disk_raw(sb,p+(ok[0]?B:0),w->b,B);if(rc)return rc;
    return fence(sb);
}
