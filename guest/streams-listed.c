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
#include <sys/xattr.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
static unsigned char value[65536];static char list[512];
static void stop(int ok) { printf("LISTED_STREAM_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void base(const char *p){int fd=open(p,O_RDONLY);char b[8];check(fd>=0&&read(fd,b,sizeof(b))==4&&!memcmp(b,"base",4),"unnamed data unchanged");close(fd);}
static void verify(const char*dev,int sparse,int compressed){
 check(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"listed stream fixture mount");
 const char *path=compressed?"/mnt/compressed.bin":"/mnt/data.bin";
 const char *name=compressed?"user.ntfs.stream.7a6970":"user.ntfs.stream.626c6f62";
 size_t n=compressed?60000:42000;base(path);
 check(listxattr(path,NULL,0)==(ssize_t)(strlen(name)+1),"split stream one canonical name length");
 check(listxattr(path,list,sizeof(list))==(ssize_t)(strlen(name)+1)&&!strcmp(list,name),"split stream exact canonical list");
 check(getxattr(path,name,NULL,0)==(ssize_t)n,"split stream size query");
 errno=0;check(getxattr(path,name,value,n-1)<0&&errno==ERANGE,"split stream short buffer ERANGE");
 check(getxattr(path,name,value,n)==(ssize_t)n,"split stream full read");
 for(size_t i=0;i<n;i++){unsigned expected=compressed?'A':sparse&&i>=4096&&i<8192?0:(i*37+(i>>9)+13)%251;if(value[i]!=expected)check(0,"split stream byte mismatch");}
 check(1,"split named stream all bytes verified");check(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
 verify("/dev/vda",0,0);verify("/dev/vdb",1,0);verify("/dev/vdc",0,1);
 for(char c='d';c<='g';c++){char dev[]="/dev/vda";dev[7]=c;
  check(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"malformed listed stream mount");base("/mnt/data.bin");
  errno=0;check(listxattr("/mnt/data.bin",list,sizeof(list))<0&&errno==EIO,"invalid named list refused");
  errno=0;check(getxattr("/mnt/data.bin","user.ntfs.stream.626c6f62",value,sizeof(value))<0&&errno==EIO,"invalid named stream read refused");
  check(!umount("/mnt"),"bad unmount");}
 check(!mount("/dev/vdh","/mnt","rustntfs",MS_RDONLY,NULL),"overlapping split map mount");base("/mnt/data.bin");
 errno=0;check(getxattr("/mnt/data.bin","user.ntfs.stream.626c6f62",NULL,0)<0&&errno==EIO,"overlapping split named map query refused");check(!umount("/mnt"),"overlap unmount");
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");
 for(char c='a';c<='c';c++){char dev[]="/dev/vda";dev[7]=c;check(!mount(dev,"/mnt","ntfs3",MS_RDONLY,NULL),"native stock mount split ADS");base(c=='c'?"/mnt/compressed.bin":"/mnt/data.bin");check(!umount("/mnt"),"native unmount");}
 stop(1);
}
