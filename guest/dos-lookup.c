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
struct dent64{uint64_t ino;int64_t off;unsigned short len;unsigned char type;char name[];};
static void stop(int ok) { printf("DOS_LOOKUP_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void alias(unsigned i,const char*fs,const char*dev){char real[128],shortname[128],lower[128],expected[64],got[64];struct stat a,b,c;
 snprintf(real,sizeof(real),"/mnt/wide/entry-%03u-long-name.txt",i);snprintf(shortname,sizeof(shortname),"/mnt/wide/E%03u~1.TXT",i);snprintf(lower,sizeof(lower),"/mnt/wide/e%03u~1.txt",i);
 check(!stat(real,&a)&&!stat(shortname,&b)&&!stat(lower,&c),"long/short/lower lookup");
 check(a.st_ino==b.st_ino&&b.st_ino==c.st_ino&&a.st_nlink==1&&b.st_nlink==1&&c.st_nlink==1,"DOS alias same inode no added real link");
 int fd=open(lower,O_RDONLY),n=snprintf(expected,sizeof(expected),"Indexed directory record %03u\n",i);check(fd>=0&&read(fd,got,sizeof(got))==n&&!memcmp(got,expected,n),"DOS alias data exact");close(fd);
 printf("DOS_IDENTITY fs=%s dev=%s record=%u ino=%llu nlink=%lu\n",fs,dev,i,(unsigned long long)a.st_ino,(unsigned long)a.st_nlink);
}
static void enumerate(const char *fs){int fd=open("/mnt/wide",O_RDONLY|O_DIRECTORY);check(fd>=0,"open wide");unsigned count=0;int64_t cookie=-1;unsigned char buf[128];unsigned char seen[180]={0};char next[64]={0};
 for(;;){int n=syscall(SYS_getdents64,fd,buf,sizeof(buf));check(n>=0,"small-buffer getdents64");if(!n)break;for(int at=0;at<n;){struct dent64*d=(void*)(buf+at);check(d->len>=offsetof(struct dent64,name)+1&&at+d->len<=n,"valid dirent");
  if(strcmp(d->name,".")&&strcmp(d->name,"..")){unsigned number=999;int consumed=0;check(sscanf(d->name,"entry-%3u-long-name.txt%n",&number,&consumed)==1&&consumed==(int)strlen(d->name)&&number<180&&!seen[number],"unique visible long name no DOS duplicate");seen[number]=1;
   if(!strcmp(fs,"rustntfs"))check(number==count,"Rust tree-order enumeration");
   if(count==90){snprintf(next,sizeof(next),"%s",d->name);}
   count++;if(count==90)cookie=d->off;}
  at+=d->len;
 }}check(count==180&&cookie>=0&&next[0],"all 180 names and exact resume cookie");check(lseek(fd,cookie,SEEK_SET)==cookie,"seek existing readdir cookie");
 int n=syscall(SYS_getdents64,fd,buf,sizeof(buf));check(n>0,"resumed getdents64");struct dent64*d=(void*)buf;check(!strcmp(d->name,next),"resume after visible entry despite DOS aliases");close(fd);}
static void verify(const char*fs,const char*dev){
 check(!mount(dev,"/mnt",fs,MS_RDONLY,NULL),"alias fixture mount");
 alias(0,fs,dev);alias(90,fs,dev);alias(179,fs,dev);struct stat dir,shortdir,child,longchild;
 check(!stat("/mnt/wide",&dir)&&!stat("/mnt/WIDE~1",&shortdir)&&dir.st_ino==shortdir.st_ino&&S_ISDIR(shortdir.st_mode),"directory DOS alias identity");
 check(!stat("/mnt/WIDE~1/E090~1.TXT",&child)&&!stat("/mnt/wide/entry-090-long-name.txt",&longchild)&&child.st_ino==longchild.st_ino,"nested DOS directory/file alias lookup");
 enumerate(fs);alias(179,fs,dev);alias(0,fs,dev);check(access("/mnt/wide/absent~1.txt",F_OK)<0&&errno==ENOENT,"negative alias lookup exact");check(!umount("/mnt"),"alias unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
 verify("rustntfs","/dev/vda");verify("rustntfs","/dev/vdb");verify("rustntfs","/dev/vdc");
 for(char c='d';c<='h';c++){char dev[]="/dev/vda";dev[7]=c;check(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"malformed alias fixture mount");struct stat st;errno=0;
  check(stat("/mnt/wide/E090~1.TXT",&st)<0&&(errno==EIO||errno==EOPNOTSUPP),"malformed namespace/parent/duplicate/fold collision rejected");check(!umount("/mnt"),"bad unmount");}
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");verify("ntfs3","/dev/vda");verify("ntfs3","/dev/vdb");verify("ntfs3","/dev/vdc");stop(1);
}
