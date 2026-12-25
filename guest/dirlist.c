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
#include <dirent.h>
#include <string.h>
#include <errno.h>
static void stop(int ok) { printf("DIRLIST_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);} printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void __attribute__((unused)) verify(const char*fs,const char*dev){
 check(!mount(dev,"/mnt",fs,MS_RDONLY,NULL),"ro mount");
 DIR*d=opendir("/mnt/wide");check(d!=NULL,"open indexed directory");
 unsigned count=0;struct dirent*e;while((e=readdir(d)))if(strcmp(e->d_name,".")&&strcmp(e->d_name,".."))count++;
 check(count==180,"enumerate nonresident bitmap children");closedir(d);
 for(unsigned i=0;i<180;i++){
  char path[128],expect[64],got[64];
  snprintf(path,sizeof(path),"/mnt/wide/entry-%03u-long-name.txt",i);
  int n=snprintf(expect,sizeof(expect),"Indexed directory record %03u\n",i);
  int fd=open(path,O_RDONLY);if(fd<0)check(0,"lookup");
  if(read(fd,got,sizeof(got))!=n||memcmp(got,expect,n))check(0,"payload");
  close(fd);
 }
 check(1,"all 180 indexed filename lookups verified");
 check(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 module("/rust_ntfs.ko");
#ifdef DIRLIST_RW_REFUSE
 check(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite")<0&&errno==EOPNOTSUPP,"listed root explicitly forbids RW");
#else
 verify("rustntfs","/dev/vda");verify("rustntfs","/dev/vdb");verify("rustntfs","/dev/vde");
 check(!mount("/dev/vdc","/mnt","rustntfs",MS_RDONLY,NULL),"bad directory list mount");
 errno=0;int fd=open("/mnt/wide/entry-179-long-name.txt",O_RDONLY);check(fd<0,"stale directory extent rejects lookup");
 check(!umount("/mnt"),"bad unmount");
 check(!mount("/dev/vdd","/mnt","rustntfs",MS_RDONLY,NULL),"bad filename list mount");
 fd=open("/mnt/wide/entry-179-long-name.txt",O_RDONLY);check(fd<0,"stale filename reference rejected");
 check(!umount("/mnt"),"bad name unmount");check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 module("/ntfs3.ko");verify("ntfs3","/dev/vda");verify("ntfs3","/dev/vdb");verify("ntfs3","/dev/vde");
#endif
 stop(1);
}
