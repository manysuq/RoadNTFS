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
static void stop(int ok) { printf("HARDLINK_PREP=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}}
static void __attribute__((unused)) file(const char*path,const char*data){int fd=open(path,O_CREAT|O_EXCL|O_WRONLY,0644);check(fd>=0,"file create");check(write(fd,data,strlen(data))==(ssize_t)strlen(data),"file write");check(!fsync(fd),"fsync");close(fd);}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 int fd=open("/ntfs3.ko",O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"load stock");close(fd);
 check(!mount("/dev/vda","/mnt","ntfs3",0,NULL),"stock RW mount");
#ifdef HARDLINK_ADD
 struct stat before,after;
 check(!stat("/mnt/links/OnlyLongName.txt",&before),"DOS pair stat");
 printf("STOCK_DOS_PAIR_NLINK=%lu\n",(unsigned long)before.st_nlink);
 check(!link("/mnt/links/OnlyLongName.txt","/mnt/other/dos-second.txt"),"second DOS-paired hardlink");
 check(!link("/mnt/links/OnlyLongName.txt","/mnt/third/dos-third.txt"),"third DOS-paired hardlink");
 check(!stat("/mnt/other/dos-second.txt",&after),"DOS + hardlinks stat");
 printf("STOCK_DOS_HARDLINK_NLINK=%lu\n",(unsigned long)after.st_nlink);
#else
 check(!mkdir("/mnt/links",0755)&&!mkdir("/mnt/other",0755)&&!mkdir("/mnt/third",0755),"create directories");
 file("/mnt/links/LongFilename.txt","three hard links\n");
 check(!link("/mnt/links/LongFilename.txt","/mnt/other/second.txt"),"second hardlink");
 check(!link("/mnt/links/LongFilename.txt","/mnt/third/third.txt"),"third hardlink");
 file("/mnt/links/OnlyLongName.txt","single DOS-paired file\n");
 file("/mnt/links/PlainName.txt","single plain file\n");
 file("/mnt/links/SHORT.TXT","combined Win32 DOS name\n");
 struct stat st;check(!stat("/mnt/other/second.txt",&st)&&st.st_nlink==3,"stock hardlink count before DOS");
#endif
 sync();check(!umount("/mnt"),"unmount");stop(1);
}
