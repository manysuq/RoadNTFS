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
#include <string.h>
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
 check(!mkdir("/mnt/foo",0755),"unicode target dir");
 const char data[]="Native Unicode target\n";
 fd=open("/mnt/foo/Привет.txt",O_WRONLY|O_CREAT|O_EXCL,0644);
 check(fd>=0&&write(fd,data,sizeof(data)-1)==sizeof(data)-1&&!fsync(fd)&&!close(fd),"unicode target");
 check(!symlink("foo/Привет.txt","/mnt/unicode-link"),"unicode symlink");
 check(!symlink("link","/mnt/chain"),"chain");
 check(!symlink("cycle-b","/mnt/cycle-a")&&!symlink("cycle-a","/mnt/cycle-b"),"cycle");
 check(!symlink("missing.txt","/mnt/dangling"),"dangling");
 check(!symlink("escape","/mnt/unsafe-chain"),"unsafe chain");
 sync();check(!umount("/mnt"),"unmount");stop(1);
}
