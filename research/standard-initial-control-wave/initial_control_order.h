/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef RNTFS_INITIAL_CONTROL_ORDER_H
#define RNTFS_INITIAL_CONTROL_ORDER_H
/* Existing H/D/C order: header0 pages4..7, header1 pages0..3,
 * header2 pages8..11, then pages12..37. Independently checked against
 * actual ss_off before any grouped capture. */
#define RNTFS_INITIAL_CTL_N 38U
#define RNTFS_INITIAL_CTL_WAVE 32U
static inline int rntfs_initial_control_slot(unsigned int i)
{
    if(i>=RNTFS_INITIAL_CTL_N)return -1;
    return i<4?(int)i+4:i<8?(int)i-4:(int)i;
}
#endif
