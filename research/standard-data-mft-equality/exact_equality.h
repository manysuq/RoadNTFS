/* SPDX-License-Identifier: GPL-2.0-only
 * Equality-only full native group comparator, not a hash or authority.
 * The caller still supplies the exact current coherent referenced bytes
 * and the complete admitted expected bytes, checks all read/geometry
 * errors, and keeps the original reference lifetime.
 */
#ifndef RNTFS_STANDARD_MFT_EQUALITY_H
#define RNTFS_STANDARD_MFT_EQUALITY_H
#ifdef RNTFS_EQ_HOST
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef uint64_t rntfs_eqword;
#else
#include <linux/types.h>
#include <linux/string.h>
typedef u64 rntfs_eqword;
#endif

/* Exact byte loads, no strict-aliasing assumption or FPU/SIMD requirement. */
static inline rntfs_eqword rntfs_eq_load(const unsigned char *p)
{
    rntfs_eqword x;
    __builtin_memcpy(&x,p,sizeof(x));
    return x;
}

/* Return true iff every pair of corresponding bytes is identical.
 * Unlike a lexical memcmp, the aligned path reduces eight independent
 * differences with OR: unlike XOR reduction across words, no differing
 * bit can cancel. No padding, speculative wider read or omitted tail.
 * Every unsuitable size/alignment uses the original exact memcmp.
 */
static __attribute__((__noinline__)) bool rntfs_exact_page_equal(
    const unsigned char *a,const unsigned char *b,size_t count,bool *fast)
{
    *fast=false;
    if(!count)return true;
    if(!a||!b)return false;
    if(count>4096||count%64||(((unsigned long)a|(unsigned long)b)&7))
        return !memcmp(a,b,count);
    *fast=true;
    do{
        rntfs_eqword d0=(rntfs_eq_load(a)^rntfs_eq_load(b))|
                        (rntfs_eq_load(a+8)^rntfs_eq_load(b+8));
        rntfs_eqword d1=(rntfs_eq_load(a+16)^rntfs_eq_load(b+16))|
                        (rntfs_eq_load(a+24)^rntfs_eq_load(b+24));
        rntfs_eqword d2=(rntfs_eq_load(a+32)^rntfs_eq_load(b+32))|
                        (rntfs_eq_load(a+40)^rntfs_eq_load(b+40));
        rntfs_eqword d3=(rntfs_eq_load(a+48)^rntfs_eq_load(b+48))|
                        (rntfs_eq_load(a+56)^rntfs_eq_load(b+56));
        if((d0|d1)|(d2|d3))return false;
        a+=64;b+=64;count-=64;
    }while(count);
    return true;
}
#endif
