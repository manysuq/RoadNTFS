/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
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
static unsigned char value[65536];
static void stop(int ok){printf("METADATA_GUEST=%s\n",ok?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void report(const char *fs,const char *p,const char*name,int available){
 errno=0;ssize_t n=getxattr(p,name,NULL,0);if(!available){check(n<0&&(errno==ENOENT||errno==ENODATA),"stock legacy SD unavailable");return;}
 check(n>0&&n<=(ssize_t)sizeof(value),"metadata size query");errno=0;
 ssize_t short_rc=getxattr(p,name,value,n-1);
 if(!strcmp(fs,"rustntfs"))check(short_rc<0&&errno==ERANGE,"metadata short ERANGE");
 else { printf("STOCK_SHORT errno=%d rc=%zd name=%s\n",errno,short_rc,name);check(short_rc<0,"stock short refusal"); }
 check(getxattr(p,name,value,n)==n,"metadata exact size read");printf("METADATA fs=%s path=%s name=%s hex=",fs,p,name);for(ssize_t j=0;j<n;j++)printf("%02x",value[j]);puts("");
}
static void verify(const char *fs,int stock){
 const char *paths[]={"/mnt/hello.txt","/mnt","/mnt/modern.txt","/mnt/modern-dir"};
 for(size_t i=0;i<sizeof(paths)/sizeof(paths[0]);i++){
  const char *p=paths[i];report(fs,p,"system.ntfs_attrib",1);report(fs,p,"system.ntfs_attrib_be",1);report(fs,p,"system.ntfs_security",!stock||i>=2);
  ssize_t n=listxattr(p,(char*)value,sizeof(value));
  if(stock){check(n>=0,"stock listxattr query");for(ssize_t at=0;at<n;){size_t len=strnlen((char*)value+at,n-at);check(len<(size_t)(n-at)&&strncmp((char*)value+at,"system.ntfs_",12),"no virtual metadata in native EA list");at+=(ssize_t)len+1;}}
  else check(n==0||(errno==EOPNOTSUPP&&(i==1||i==3)),"virtual metadata not advertised");
  check(setxattr(p,"system.ntfs_attrib","x",1,0)<0,"no metadata setter on RO");check(removexattr(p,"system.ntfs_security")<0,"no security descriptor removal");
 }
 if(!stock){
  check(!seteuid(1000),"unprivileged test");errno=0;check(getxattr("/mnt/hello.txt","system.ntfs_security",value,sizeof(value))<0&&errno==EACCES,"raw descriptor administrator-only");check(getxattr("/mnt/hello.txt","system.ntfs_attrib",value,4)==4,"ordinary DOS flags readable");check(!seteuid(0),"restore guest uid");
 }
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#ifdef METADATA_RW
 check(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite"),"mutable mount");
 errno=0;check(getxattr("/mnt/hello.txt","system.ntfs_attrib",value,4)<0&&errno==EOPNOTSUPP,"mutable DOS query refused");
 errno=0;check(getxattr("/mnt/hello.txt","system.ntfs_security",NULL,0)<0&&errno==EOPNOTSUPP,"mutable SD query refused");
 check(setxattr("/mnt/hello.txt","system.ntfs_attrib",value,4,0)<0,"no mutable DOS setter");
 check(removexattr("/mnt/hello.txt","system.ntfs_security")<0,"no mutable SD removal");
 check(!umount("/mnt"),"unmount");stop(1);
#endif
 check(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL),"Rust metadata mount");verify("rustntfs",0);check(!umount("/mnt"),"unmount");
 for(char c='b';c<='h';c++){char dev[]="/dev/vda";dev[7]=c;const char *p=c<='c'?"/mnt/hello.txt":"/mnt/modern.txt";
  check(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"malformed metadata mount");errno=0;check(getxattr(p,"system.ntfs_security",NULL,0)<0&&(errno==EIO||errno==EOPNOTSUPP),"malformed descriptor/index/mirror/hash/ID refused at size query");
  errno=0;check(getxattr(p,"system.ntfs_security",value,sizeof(value))<0&&(errno==EIO||errno==EOPNOTSUPP),"malformed descriptor/index/mirror/hash/ID refused at read");
  check(getxattr(p,"system.ntfs_attrib",value,4)==4,"unrelated DOS flags still readable");int fd=open(p,O_RDONLY);check(fd>=0&&read(fd,value,sizeof(value))>0,"ordinary data remains readable");close(fd);check(!umount("/mnt"),"unmount");
 }
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");check(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,NULL),"stock metadata mount");verify("ntfs3",1);check(!umount("/mnt"),"unmount");stop(1);
}
