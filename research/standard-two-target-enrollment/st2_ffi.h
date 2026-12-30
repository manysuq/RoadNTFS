/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef ROADNTFS_ST2_FFI_H
#define ROADNTFS_ST2_FFI_H
#ifdef __KERNEL__
#include <linux/types.h>
#include <linux/string.h>
#include <linux/errno.h>
#else
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <errno.h>
typedef uint8_t u8;typedef uint16_t u16;typedef uint32_t u32;typedef uint64_t u64;
#endif
enum {ST2_N=2,ST2_P=4096,ST2_PAGES=4096,ST2_RUNS=32};
struct st2_run {u64 vcn,lcn,pages;};
struct st2_origin {u32 id;u16 seq,reserved;u64 bytes,group;size_t count;struct st2_run runs[ST2_RUNS];};
struct st2_stamp {u64 rank,ticks;};
struct st2_bytes {const u8 *p;size_t n;};
struct st2_mut {u8 *p;size_t n;};
struct st2_block_desc {u64 lcn;struct st2_bytes data;};
struct st2_blocks {const struct st2_block_desc *p;size_t n;};
struct st2_input {u64 ids[18];struct st2_bytes raw,fields[8];struct st2_blocks index[3];const u64 *lcns;size_t count;struct st2_bytes wire;u8 pin_seed[32],pin_en[32];};
struct st2_report {u64 validated,groups,allocated,target[2],parent[2],leaf[2];};
struct st2_delta {u64 physical,offset;u8 after[ST2_P];};
struct st2_view {const struct st2_delta *pair;const u8 *before[2];u64 token;};
_Static_assert(sizeof(void*)==8,"64-bit bounded ABI only");
_Static_assert(sizeof(struct st2_origin)==800,"origin ABI");
_Static_assert(sizeof(struct st2_input)==432,"input ABI");
_Static_assert(sizeof(struct st2_view)==32,"view ABI");
_Static_assert(sizeof(struct st2_report)==72,"report ABI");
extern size_t rntfs_st2_slot_size(void);
extern size_t rntfs_st2_bind_full_size(void);
extern size_t rntfs_st2_stamp_size(void);
extern size_t rntfs_st2_shadow_size(void);
/* Read-only check, consumes no owner or stamp and returns no capability.
 * The caller must hold the mount lifetime and write_lock throughout;
 * report is defined only on a zero result. */
extern int rntfs_st2_verify_ro(void *,const void *,const struct st2_input *,struct st2_mut,
    struct st2_mut,struct st2_mut,struct st2_mut,struct st2_mut,struct st2_report *);
extern int rntfs_st2_init(void *,const void *,const struct st2_input *,struct st2_mut,struct st2_mut,struct st2_mut,
    struct st2_mut,struct st2_mut,struct st2_mut,struct st2_mut,struct st2_mut,struct st2_report *);
extern int rntfs_st2_workspace_ok(void *,size_t,const u8 *,size_t,size_t);
extern int rntfs_st2_origin(void *,size_t,size_t,struct st2_origin *);
extern int rntfs_st2_map(void *,size_t,size_t,const void *,const void *,size_t,u64,u16,u64,u64 *,u64 *);
extern int rntfs_st2_offer(void *,size_t,size_t,u64,u64);
extern int rntfs_st2_prepare(void *,size_t,u32,size_t,u64,u64,struct st2_bytes,struct st2_mut,struct st2_mut,u64 *);
extern int rntfs_st2_borrow(void *,size_t,u64,struct st2_view *);
extern int rntfs_st2_abandon(void *,size_t,u64);
extern u8 *rntfs_st2_release(void *,size_t);
struct st2_adapter;
size_t st2_adapter_size(void);
size_t st2_stamps_size(void);
int st2_adapter_init(struct st2_adapter *,void *,size_t,const void *,struct st2_stamp *,struct st2_stamp *);
int st2_pin(struct st2_adapter *,size_t,const void *,const void *,size_t,u64,u16,u64);
int st2_mark(struct st2_adapter *,size_t,const void *,u64,u32,u32);
int st2_plan(struct st2_adapter *,size_t,const void *,const u32 *,size_t,u64 *,struct st2_stamp *);
#ifdef ST2_HOST
int st2_retire_model(struct st2_adapter *,size_t,const u32 *,size_t,u64);
#endif
/* No actual checked publish/ACK or DATA write function in this stage. */
#endif
