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
static void stop(int ok) { printf("LINK_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void valid(int stock,const char *path,const char *expected){
 char buf[128];struct stat st;
 check(!lstat(path,&st)&&S_ISLNK(st.st_mode),"lstat symbolic link");
 int n=readlink(path,buf,sizeof(buf));
 if(n>0)printf("target: %.*s\n",n,buf);
 check(n==(int)strlen(expected)&&!memcmp(buf,expected,n),"exact link target");
 check(readlink(path,buf,3)==3&&!memcmp(buf,expected,3),"short readlink");
 if(!stock){errno=0;int fd=open(path,O_RDONLY);check(fd<0&&errno==EOPNOTSUPP,"no VFS link traversal");}
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
 check(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL),"Rust RO mount");
 valid(0,"/mnt/link","hello.txt");valid(0,"/mnt/unicode-link","foo/Привет.txt");
 char buf[128];check(readlink("/mnt/escape",buf,sizeof(buf))<0,"dotdot refused");check(readlink("/mnt/absolute",buf,sizeof(buf))<0,"absolute refused");
 check(!umount("/mnt"),"unmount");
 check(!mount("/dev/vdb","/mnt","rustntfs",MS_RDONLY,NULL),"bad offset fixture mount");
 check(readlink("/mnt/link",buf,sizeof(buf))<0,"malformed path offset refused");check(!umount("/mnt"),"unmount");
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");
 check(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,NULL),"stock RO mount");
 valid(1,"/mnt/link","hello.txt");valid(1,"/mnt/unicode-link","foo/Привет.txt");
 check(!umount("/mnt"),"unmount");stop(1);
}
