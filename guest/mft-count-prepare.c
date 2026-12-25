/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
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
static void stop(int ok){printf("MFT_COUNT_PREP=%s\n",ok?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL %s (%m)\n",what);stop(0);}}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");int fd=open("/ntfs3.ko",O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"stock module");close(fd);
 check(!mount("/dev/vda","/mnt","ntfs3",0,NULL),"stock writable fixture mount");
 for(unsigned group=0;group<70;group++){
  char dir[64];snprintf(dir,sizeof(dir),"/mnt/bulk-%03u",group);check(!mkdir(dir,0755),"create real directory");int d=open(dir,O_RDONLY|O_DIRECTORY);check(d>=0,"open directory");
  for(unsigned i=0;i<1000;i++){char name[32];snprintf(name,sizeof(name),"item-%03u.dat",i);fd=openat(d,name,O_WRONLY|O_CREAT|O_EXCL,0644);check(fd>=0,"create native file");
   if(i==999){char payload[64];int n=snprintf(payload,sizeof(payload),"Real NTFS MFT fixture group=%03u\n",group);check(write(fd,payload,n)==n,"native payload");}
   check(!close(fd),"close file");}
  check(!close(d),"close dir");if(group%5==4){sync();printf("MFT_COUNT_PREP_PROGRESS=%u\n",(group+1)*1000);}
 }
 struct stat st;check(!stat("/mnt/bulk-069/item-999.dat",&st)&&st.st_ino>65535,"native high-number inode");printf("MFT_COUNT_HIGH_INODE=%llu\n",(unsigned long long)st.st_ino);
 sync();check(!umount("/mnt"),"unmount");stop(1);
}
