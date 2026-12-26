/* SPDX-License-Identifier: GPL-2.0-only */
/* Cross-format refusal on fixed private synthetic guest PID1 only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#ifdef FC_PACKED
#define PACKED ",experimental_redo_packed"
#else
#define PACKED ""
#endif
#define COMMON ",experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint" PACKED
static void stop(int good){printf("FORMAT_CROSS_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",what,errno);stop(0);}printf("PASS: %s\n",what);}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");int fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"private module");close(fd);
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async" COMMON)<0&&errno==EUCLEAN,"opposite initialized on-media format refused");
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init" COMMON)<0&&errno==EUCLEAN,"opposite nonzero anchor explicit init refused");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"private unload");stop(1);}
