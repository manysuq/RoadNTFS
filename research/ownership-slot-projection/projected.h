/* SPDX-License-Identifier: GPL-2.0-only
 * The durable map names at most 64 leased slots regardless of target pages.
 * Relationship law for the fixed, reciprocal compact map: the new request
 * can retire prior occupants; it cannot reassign them in place. Admissions
 * occupy a prefix of previously free j, in increasing target VCN order.
 * This is the same sorted exchange as replaying all 4096 logical VCNs.
 * Call sites never use a capacity miss as permission to use foreign blocks. */
static bool ps_relation(const u8 *prior,const u8 *next)
{
    unsigned int j,was,now,last=0;
    bool changed=false,free_seen=false;
    if(!ps_valid(prior)||!ps_valid(next))return false;
    for(j=0;j<PS_K;j++){
        was=ps_val(prior,j);now=ps_val(next,j);
        if(was){
            if(was==now)continue;
            if(now)return false;
            changed=true; /* released prior j cannot be re-used by this D */
            continue;
        }
        if(!now){free_seen=true;continue;}
        if(free_seen || now<=last || rside(prior,now-1))return false;
        last=now;changed=true;
    }
    return changed;
}
