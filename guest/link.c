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
#include <linux/openat2.h>
static void stop(int ok) { printf("LINK_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void read_exact(int fd,const char *expected){char buf[256];size_t n=strlen(expected);
 check(fd>=0&&read(fd,buf,sizeof(buf))==(ssize_t)n&&!memcmp(buf,expected,n),"actual target bytes");close(fd);
}
static void valid(const char *path,const char *expected,const char *data){
 char buf[128];struct stat st,target;
 check(!lstat(path,&st)&&S_ISLNK(st.st_mode),"lstat symbolic link");
 int n=readlink(path,buf,sizeof(buf));
 if(n>0)printf("target: %.*s\n",n,buf);
 check(n==(int)strlen(expected)&&!memcmp(buf,expected,n),"exact link target");
 check(readlink(path,buf,3)==3&&!memcmp(buf,expected,3),"short readlink");
 check(!stat(path,&target)&&S_ISREG(target.st_mode)&&target.st_ino!=st.st_ino,"follow stat target");
 read_exact(open(path,O_RDONLY),data);
 errno=0;check(open(path,O_RDONLY|O_NOFOLLOW)<0&&errno==ELOOP,"O_NOFOLLOW");
}
static void verify(int stock){
 const char hello[]="Hello from the Rust NTFS kernel driver!\n";
 valid("/mnt/link","hello.txt",hello);valid("/mnt/unicode-link","foo/Привет.txt","Native Unicode target\n");
 valid("/mnt/chain","link",hello);if(!stock)read_exact(open("/mnt/LINK",O_RDONLY),hello);
 char buf[128];errno=0;check(open("/mnt/cycle-a",O_RDONLY)<0&&errno==ELOOP,"VFS loop detection");
 errno=0;check(open("/mnt/dangling",O_RDONLY)<0&&errno==ENOENT,"dangling target ENOENT");
 check(readlink("/mnt/dangling",buf,sizeof(buf))==11&&!memcmp(buf,"missing.txt",11),"dangling textual target");
 int dir=open("/mnt",O_RDONLY|O_DIRECTORY);check(dir>=0,"relative dirfd");
 struct open_how how={.flags=O_RDONLY,.resolve=RESOLVE_BENEATH|RESOLVE_NO_XDEV};
 read_exact(syscall(SYS_openat2,dir,"chain",&how,sizeof(how)),hello);
 how.resolve=RESOLVE_NO_SYMLINKS;errno=0;check(syscall(SYS_openat2,dir,"link",&how,sizeof(how))<0&&errno==ELOOP,"RESOLVE_NO_SYMLINKS");close(dir);
 if(!stock){
  check(readlink("/mnt/escape",buf,sizeof(buf))<0&&open("/mnt/escape",O_RDONLY)<0,"dotdot refused");
  check(readlink("/mnt/absolute",buf,sizeof(buf))<0&&open("/mnt/absolute",O_RDONLY)<0,"absolute refused");
  check(open("/mnt/unsafe-chain",O_RDONLY)<0,"unsafe subsequent link refused");
 }
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
 check(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL),"Rust RO mount");
 verify(0);
 char buf[128];
 check(!umount("/mnt"),"unmount");
 check(!mount("/dev/vdb","/mnt","rustntfs",MS_RDONLY,NULL),"bad offset fixture mount");
 check(readlink("/mnt/link",buf,sizeof(buf))<0&&open("/mnt/link",O_RDONLY)<0,"malformed path offset refused");check(!umount("/mnt"),"unmount");
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");
 check(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,NULL),"stock RO mount");
 verify(1);
 check(!umount("/mnt"),"unmount");stop(1);
}
