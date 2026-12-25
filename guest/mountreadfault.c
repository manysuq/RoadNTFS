/* SPDX-License-Identifier: GPL-2.0-only */
/* Required readonly table read failure must reject mount, not retry silently. */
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
static void stop(int good){printf("MOUNTREAD_FAULT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *l){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",l,errno);stop(0);}}
int main(void){if(getpid()!=1)return 125;setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");int fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"load");close(fd);ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL)<0&&errno==EIO,"actual required read EIO refuses mount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload after failed mount");puts("PASS: requested table read EIO fails closed");stop(1);}
