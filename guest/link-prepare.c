/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <errno.h>
static void stop(int ok) { printf("LINK_PREP=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 int fd=open("/ntfs3.ko",O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"load stock");close(fd);
 check(!mount("/dev/vda","/mnt","ntfs3",0,NULL),"stock mount");
 check(!symlink("hello.txt","/mnt/link"),"symlink");
 check(!symlink("../escape","/mnt/escape"),"unsafe symlink");
 check(!symlink("/etc/passwd","/mnt/absolute"),"absolute symlink");
 check(!symlink("foo/Привет.txt","/mnt/unicode-link"),"unicode symlink");
 sync();check(!umount("/mnt"),"unmount");stop(1);
}
