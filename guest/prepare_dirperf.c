/* SPDX-License-Identifier: GPL-2.0-only */
/* Native NTFS3 prepares an additional synthetic directory workload. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
static void stop(int ok){printf("DIRPERF_PREP=%s\n",ok?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void die(const char *s){perror(s);stop(0);}
static void file(const char *path,unsigned dir,unsigned n){
 int fd=open(path,O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC,0644);if(fd<0)die(path);
 char b[80];int len=snprintf(b,sizeof(b),"directory=%03u entry=%04u synthetic data\n",dir,n);
 if(write(fd,b,len)!=len||close(fd))die("write/close");
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 if(mount("devtmpfs","/dev","devtmpfs",0,NULL)&&errno!=EBUSY)die("devtmpfs");
 int fd=open("/ntfs3.ko",O_RDONLY);if(fd<0||syscall(SYS_finit_module,fd,"",0))die("load ntfs3");close(fd);
 if(mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"))die("native mount");
 if(mkdir("/mnt/huge",0755)||mkdir("/mnt/many",0755))die("mkdir");
 char path[128];
 for(unsigned i=0;i<1200;i++){
  snprintf(path,sizeof(path),"/mnt/huge/directory-item-%04u-extended-name.txt",i);file(path,999,i);
 }
 for(unsigned d=0;d<24;d++){
  snprintf(path,sizeof(path),"/mnt/many/group-%03u",d);if(mkdir(path,0755))die("group mkdir");
  for(unsigned i=0;i<200;i++){
   snprintf(path,sizeof(path),"/mnt/many/group-%03u/directory-item-%04u-extended-name.txt",d,i);file(path,d,i);
  }
 }
 sync();if(umount("/mnt"))die("umount");printf("PREP_COUNTS=1200+4800_files\n");stop(1);
}
