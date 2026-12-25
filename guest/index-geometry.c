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
#include <stdint.h>
#include <stddef.h>
struct dent64 {uint64_t ino;int64_t off;unsigned short len;unsigned char type;char name[];};
static void stop(int ok){printf("INDEX_GEOMETRY_GUEST=%s\n",ok?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL %s (%m)\n",what);stop(0);}}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void enumerate(const char *fs){
 int fd=open("/mnt/wide",O_RDONLY|O_DIRECTORY);check(fd>=0,"open wide");unsigned count=0;unsigned char seen[180]={0},buf[96];int64_t cookie=-1;char next[64]={0};
 for(;;){int n=syscall(SYS_getdents64,fd,buf,sizeof(buf));check(n>=0,"small getdents");if(!n)break;for(int at=0;at<n;){struct dent64*d=(void*)(buf+at);check(d->len>=offsetof(struct dent64,name)+1&&at+d->len<=n,"dirent bounds");
  check(strnlen(d->name,d->len - offsetof(struct dent64,name))<d->len - offsetof(struct dent64,name),"dirent NUL");
  if(strcmp(d->name,".")&&strcmp(d->name,"..")){unsigned num=999;int consumed=0;check(sscanf(d->name,"entry-%3u-long-name.txt%n",&num,&consumed)==1&&consumed==(int)strlen(d->name)&&num<180&&!seen[num],"unique indexed name");seen[num]=1;
   if(!strcmp(fs,"rustntfs"))check(num==count,"Rust tree ordering");
   if(count==90)snprintf(next,sizeof(next),"entry-%03u-long-name.txt",num);
   count++;if(count==90)cookie=d->off;
  }at+=d->len;}}
 check(count==180&&cookie>=0&&next[0],"180 names and valid cookie");check(lseek(fd,cookie,SEEK_SET)==cookie,"seek cookie");int n=syscall(SYS_getdents64,fd,buf,sizeof(buf));check(n>0&&!strcmp(((struct dent64*)buf)->name,next),"exact resumed visible entry");close(fd);
}
static void verify(const char *fs,const char *dev){
 check(!mount(dev,"/mnt",fs,MS_RDONLY,NULL),"geometry mount");enumerate(fs);
 for(unsigned i=0;i<180;i++){char path[128],expected[64],got[64];snprintf(path,sizeof(path),"/mnt/wide/entry-%03u-long-name.txt",i);int n=snprintf(expected,sizeof(expected),"Indexed directory record %03u\n",i);int fd=open(path,O_RDONLY);check(fd>=0&&read(fd,got,sizeof(got))==n&&!memcmp(got,expected,n),"exact indexed payload");close(fd);}
 check(access("/mnt/wide/nonexistent",F_OK)<0&&errno==ENOENT,"negative lookup");check(!umount("/mnt"),"unmount");printf("INDEX_GEOMETRY_PASS fs=%s dev=%s names=180 payloads=180\n",fs,dev);
}
/* Current stock ntfs3 mounts the 64K per-index fixture but its readdir
 * may refuse it; record actual behavior independently of the libntfs oracle. */
static void stock_64(void){
 check(!mount("/dev/vdd","/mnt","ntfs3",MS_RDONLY,NULL),"stock 64K mount");
 int fd=open("/mnt/wide",O_RDONLY|O_DIRECTORY);check(fd>=0,"stock 64K open directory");unsigned char buf[1024];int count=0,n;
 for(;;){errno=0;n=syscall(SYS_getdents64,fd,buf,sizeof(buf));if(n<=0)break;
  for(int at=0;at<n;){struct dent64*d=(void*)(buf+at);check(d->len>=offsetof(struct dent64,name)+1&&at+d->len<=n,"stock 64K dirent bounds");if(strcmp(d->name,".")&&strcmp(d->name,".."))count++;at+=d->len;}}
 printf("INDEX_GEOMETRY_STOCK_64K names=%d final=%d errno=%d\n",count,n,errno);close(fd);
 for(unsigned i=0;i<180;i+=89){char path[128],expected[64],got[64];snprintf(path,sizeof(path),"/mnt/wide/entry-%03u-long-name.txt",i);int wanted=snprintf(expected,sizeof(expected),"Indexed directory record %03u\n",i);errno=0;fd=open(path,O_RDONLY);
  if(fd>=0){check(read(fd,got,sizeof(got))==wanted&&!memcmp(got,expected,wanted),"stock 64K returned data exact");close(fd);printf("STOCK_64K_READ %u PASS\n",i);}else printf("STOCK_64K_READ %u refused errno=%d\n",i,errno);}
 check(!umount("/mnt"),"stock 64K unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#ifdef INDEX_GEOMETRY_RW
 errno=0;check(mount("/dev/vdb","/mnt","rustntfs",0,"experimental_overwrite")<0&&errno==EOPNOTSUPP,"large BPB index default RW refusal");
 check(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite"),"normal BPB mutable mount");
 errno=0;check(open("/mnt/wide/entry-000-long-name.txt",O_RDONLY)<0&&errno==EOPNOTSUPP,"large per-directory index mutable lookup refused");
 int fd=open("/mnt/wide",O_RDONLY|O_DIRECTORY);check(fd>=0,"mutable directory inode");unsigned char buf[128];int n=syscall(SYS_getdents64,fd,buf,sizeof(buf));
 if(n>0){for(int at=0;at<n;){struct dent64*d=(void*)(buf+at);check(d->len>=offsetof(struct dent64,name)+1&&at+d->len<=n&&(!strcmp(d->name,".")||!strcmp(d->name,"..")),"only dots before refusal");at+=d->len;}errno=0;n=syscall(SYS_getdents64,fd,buf,sizeof(buf));}
 check(n<0&&errno==EOPNOTSUPP,"large per-directory mutable readdir refusal");close(fd);check(!umount("/mnt"),"unmount");puts("INDEX_GEOMETRY_RW_REFUSED");stop(1);
#endif
 for(char c='a';c<='f';c++){char dev[]="/dev/vda";dev[7]=c;verify("rustntfs",dev);}
 for(char c='g';c<='k';c++){char dev[]="/dev/vda";dev[7]=c;check(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"malformed geometry mount");
  int fd=open("/mnt/wide/entry-000-long-name.txt",O_RDONLY);check(fd<0&&(errno==EIO||errno==EOPNOTSUPP),"corrupt larger index refusal");
  check(!umount("/mnt"),"unmount");printf("INDEX_GEOMETRY_CORRUPT_REFUSED %s\n",dev);}
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");
 for(char c='a';c<='e';c++){char dev[]="/dev/vda";dev[7]=c;if(c=='d')stock_64();else verify("ntfs3",dev);}
 errno=0;check(mount("/dev/vdf","/mnt","ntfs3",MS_RDONLY,NULL)<0&&errno==EINVAL,"stock 16K BPB default refusal");printf("INDEX_GEOMETRY_STOCK_BOOT_REFUSED\n");stop(1);
}
