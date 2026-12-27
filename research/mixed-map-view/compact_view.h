/* SPDX-License-Identifier: GPL-2.0-only
 * Normal fixed-home admission for a 4,096-page target sharing up to 64
 * exchange slots with one smaller native reservation. No I/O or allocation.
 * Call after parsing actual FILE records. This does not replace ownership
 * census, selector integrity, current native FILE checks, or generation fences.
 */
#define CV_PAGES 4096U
#define CV_LIMIT 64U
#define CV_NONE 65535U
struct cv_run {u64 vcn,lcn,n;};
struct cv_view {u64 epoch,target,pool;unsigned int slots;unsigned short at[CV_LIMIT];};
static bool cv_bounds(u64 a,unsigned int na,u64 b,unsigned int nb)
{
    u64 max=(~(u64)0)/4096;
    return a>0&&b>0&&na==CV_PAGES&&nb>0&&nb<=CV_LIMIT&&
        a<=max-na&&b<=max-nb&&(a+na<=b||b+nb<=a);
}
static bool cv_fold(struct cv_view *v,const struct cv_run *runs,unsigned int nr,unsigned int which)
{
    unsigned int j,done=0,limit=which?v->slots:CV_PAGES;
    if(!nr||nr>32)return false;
    for(j=0;j<nr;j++){
        const struct cv_run *r=&runs[j];unsigned int k;
        if(!r->n||r->vcn!=done||r->n>limit-done||r->lcn>(~(u64)0)/4096-r->n)return false;
        for(k=0;k<r->n;k++){
            unsigned int n=done+k;u64 l=r->lcn+k;
            if(!which){
                if(l!=v->target+n){
                    if(l<v->pool||l-v->pool>=v->slots)return false;
                    if(v->at[l-v->pool]!=CV_NONE)return false;
                    v->at[l-v->pool]=(unsigned short)n;
                }
            }else{
                u64 need=v->at[n]==CV_NONE?v->pool+n:v->target+v->at[n];
                if(l!=need)return false;
            }
        }
        done+=r->n;
    }
    return done==limit;
}
static bool cv_observe(struct cv_view *v,u64 epoch,u64 a,u64 b,unsigned int slots,
        const struct cv_run *target,unsigned int tn,const struct cv_run *pool,unsigned int pn)
{
    unsigned int i;
    if(!cv_bounds(a,CV_PAGES,b,slots))return false;
    v->epoch=epoch;v->target=a;v->pool=b;v->slots=slots;
    for(i=0;i<CV_LIMIT;i++)v->at[i]=CV_NONE;
    return cv_fold(v,target,tn,0)&&cv_fold(v,pool,pn,1);
}
static bool cv_span(const struct cv_view *v,u64 epoch,unsigned int start,unsigned int n,const u64 *phys)
{
    unsigned int i,j;
    if(v->epoch!=epoch||!n||n>4||start>CV_PAGES-n)return false;
    for(i=0;i<n;i++){
        u64 l=v->target+start+i;
        for(j=0;j<v->slots;j++)if(v->at[j]==start+i){l=v->pool+j;break;}
        if(phys[i]!=4096*l)return false;
    }
    return true;
}
static void cv_pack(const struct cv_view *v,unsigned char out[2*CV_LIMIT])
{
    unsigned int j;
    /* Count, epoch, file identities and immutable anchors belong to the
     * surrounding F header. Remaining entries have a unique free encoding. */
    for(j=0;j<CV_LIMIT;j++){
        unsigned short x=v->at[j];out[2*j]=x&255;out[2*j+1]=x>>8;
    }
}
