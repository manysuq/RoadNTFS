/* SPDX-License-Identifier: GPL-2.0-only */
/* Normalize the exact coherent compare outcome. A shadow disagreement,
 * read error, or non-equality can never authorize the next DATA write. */
#ifndef RNTFS_CONTROL_DECISION_H
#define RNTFS_CONTROL_DECISION_H
static inline int rntfs_control_compare_result(int primary,int scalar,bool shadow)
{
    int result=primary==1?0:primary==0?-EUCLEAN:primary<0?primary:-EIO;
    if(shadow&&result!=scalar)return -EUCLEAN;
    return result;
}
#endif
