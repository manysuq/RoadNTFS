/* SPDX-License-Identifier: GPL-2.0-only
 * Pure proposal over one immutable compact owner view. No new disk address,
 * I/O, folio, global variable, lifetime or implied authorization to publish.
 * The caller owns a consistent current generation and vouches for its complete
 * native state, not just for the candidate run count. */
#ifndef RNTFS_LAB_COALESCED_PLAN_H
#define RNTFS_LAB_COALESCED_PLAN_H
#define CE_MAX_EXTRA 8u
#define CE_MAX_USER 2u
enum ce_result { CE_FITS = 0, CE_NO_FIT = 1 };
struct ce_plan {
    u8 next[RMASK];
    u16 edit[CE_MAX_EXTRA+CE_MAX_USER]; /* sorted user AND preserved VCNs */
    u16 keep[CE_MAX_EXTRA];             /* pre-selected target to preserve */
    unsigned int n, n_keep, free_after;
};
/* Callback checks COMPLETE native candidate FILEs. Return CE_NO_FIT only
 * for known capacity before persistence; return the original negative error
 * for validation, IO, allocation etc. A negative ENOSPC is NOT CE_NO_FIT. */
typedef int (*ce_native_fit_fn)(void *ctx,const u8 *candidate);
static unsigned int ce_free(const u8 *map)
{
    unsigned int j,free=0;for(j=0;j<PS_K;j++)free+=!ps_val(map,j);return free;
}
static int ce_plan_bounded(const u8 *prior,const u16 *user,unsigned int nu,
        unsigned int min_extra,unsigned int max_extra,unsigned int headroom,
        ce_native_fit_fn native_fit,void *ctx,struct ce_plan *out)
{
    u16 cold[CE_MAX_EXTRA]; unsigned int v,i,c=0,k,u,j,n; int rc;
    if(!prior||!user||!out||!native_fit||!nu||nu>CE_MAX_USER||
       min_extra>max_extra||max_extra>CE_MAX_EXTRA||headroom>PS_K)return -EINVAL;
    if(!ps_valid(prior))return -EUCLEAN;
    for(i=0;i<nu;i++)if(user[i]>=PS_N||(i&&user[i-1]>=user[i]))return -EINVAL;
    for(v=0;v<PS_N && c<max_extra;v++)if(rside(prior,v)){
        for(i=0;i<nu;i++)if(user[i]==v)break;
        if(i==nu)cold[c++]=v;         /* ascending logical VCN tie-break */
    }
    for(k=min_extra;k<=c;k++){
        memcpy(out->next,prior,RMASK);u=j=n=0;
        while(u<nu||j<k){
            if(j==k||(u<nu&&user[u]<cold[j]))out->edit[n++]=user[u++];
            else out->edit[n++]=cold[j++];
        }
        rc=0;
        for(i=0;i<n;i++){rc=ps_change(prior,out->next,out->edit[i]);if(rc)break;}
        if(rc==-ENOSPC)continue;      /* ps_change: no prior free scratch slot */
        if(rc)return rc;
        out->free_after=ce_free(out->next);
        if(out->free_after<headroom)continue;
        rc=native_fit(ctx,out->next);if(rc==CE_NO_FIT)continue;
        if(rc)return rc<0?rc:-EUCLEAN;
        memcpy(out->keep,cold,k*sizeof(cold[0]));
        out->n=n;out->n_keep=k;
        return CE_FITS;
    }
    return CE_NO_FIT;
}
#endif
