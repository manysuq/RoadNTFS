/* SPDX-License-Identifier: GPL-2.0-only */
/* Reclaimed guest dentries with prewarmed block cache, counts and actual disk sectors. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define HUGE 1200
#define SMALL 200
#define GROUPS 24
static void stop(int ok){printf("DIRPERF_GUEST=%s\n",ok?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void die(const char *s){perror(s);stop(0);}
static void ck(int x,const char *s){if(!x){fprintf(stderr,"FAIL: %s\n",s);stop(0);}}
static void load(const char *p){int fd=open(p,O_RDONLY);if(fd<0||syscall(SYS_finit_module,fd,"",0))die(p);close(fd);}
static double now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))die("clock");return t.tv_sec*1000+t.tv_nsec/1000000.0;}
static void drop(void){sync();int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);if(fd<0||write(fd,"3\n",2)!=2)die("drop");close(fd);}
static uint64_t files(const char *dir,unsigned group,unsigned count,int reading){
 uint64_t sum=0;char path[512],b[80],want[80];
 for(unsigned i=0;i<count;i++){
  snprintf(path,sizeof(path),"%s/directory-item-%04u-extended-name.txt",dir,i);
  int len=snprintf(want,sizeof(want),"directory=%03u entry=%04u synthetic data\n",group,i);
  if(reading){
   int fd=open(path,O_RDONLY);if(fd<0)die(path);ssize_t n=read(fd,b,sizeof(b));close(fd);
   ck(n==len&&!memcmp(b,want,len),"exact file content");sum+=n;
  }else{
   struct stat st;if(stat(path,&st))die(path);ck(st.st_size==len&&S_ISREG(st.st_mode),"exact metadata");sum+=st.st_size;
  }
 }
 return sum;
}
static uint64_t varied(const char *root,int longprefix,int reading){
 char p[256],prefix[41],buf[80],want[80];memset(prefix,'p',40);prefix[40]=0;uint64_t sum=0;unsigned count=longprefix?200:1200;
 for(unsigned i=0;i<count;i++){
  if(longprefix)snprintf(p,sizeof(p),"%s/longprefix/%s-item-%04u.txt",root,prefix,i);
  else snprintf(p,sizeof(p),"%s/varied/%c-%04u-%08x.txt",root,'a'+(i%26),i,i*2654435761u);
  int n=snprintf(want,sizeof(want),"prefix-fixture=%d entry=%04u data\n",longprefix,i);
  if(reading){int fd=open(p,O_RDONLY);if(fd<0)die(p);ssize_t r=read(fd,buf,sizeof(buf));close(fd);ck(r==n&&!memcmp(buf,want,n),"exact mixed/long content");sum+=r;}
  else {struct stat st;if(stat(p,&st))die(p);ck(st.st_size==n&&S_ISREG(st.st_mode),"exact mixed/long stat");sum+=st.st_size;}
 }return sum;
}
static void drop_slab(void){sync();int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);if(fd<0||write(fd,"2\n",2)!=2)die("guest slab drop");close(fd);}
static unsigned long long dentries(void){FILE*f=fopen("/proc/sys/fs/dentry-state","r");if(!f)die("guest dentry-state");unsigned long long active,unused;ck(fscanf(f,"%llu %llu",&active,&unused)==2,"logical dentry count");fclose(f);return active;}
static unsigned long long sectors(void){FILE*f=fopen("/sys/block/vda/stat","r");if(!f)die("vda stats");unsigned long long a,b,c;ck(fscanf(f,"%llu %llu %llu",&a,&b,&c)==3,"block stat");fclose(f);return c;}
static uint64_t actual_work(unsigned w){if(w==0)return files("/mnt/huge",999,HUGE,0);if(w==1)return varied("/mnt",0,0);return varied("/mnt",1,0);}
static void blockwork(const char *driver,int rep){const char *name[]={"common1200","varied1200","longprefix200"};const unsigned count[]={1200,1200,200};
 for(unsigned w=0;w<3;w++){
  drop();uint64_t warm=actual_work(w);unsigned long long before=dentries();drop_slab();unsigned long long after=dentries();printf("DENTRYDROP driver=%s workload=%s before=%llu after=%llu\n",driver,name[w],before,after);ck(before>=after+count[w]/2,"dentries actually reclaimed by drop_caches=2");
  unsigned long long io0=sectors();double t=now();uint64_t result=actual_work(w);double elapsed=now()-t;unsigned long long io1=sectors();ck(result==warm&&io1>=io0,"same exact metadata and sector counter");
  printf("BLOCKBENCH driver=%s workload=%s rep=%d ms=%.3f units=%u sum=%llu dentries_before=%llu dentries_after=%llu read_sectors=%llu\n",driver,name[w],rep,elapsed,count[w],(unsigned long long)result,before,after,io1-io0);
 }
}
static void variant(int which,int rep){const char *names[]={"word-base","prefix-cache","ntfs3"};const char *mods[]={"/rust_ntfs_baseline.ko","/rust_ntfs.ko","/ntfs3.ko"};int rust=which<2;
 load(mods[which]);if(mount("/dev/vda","/mnt",rust?"rustntfs":"ntfs3",MS_RDONLY,rust?NULL:"iocharset=utf8"))die("readonly fixture mount");blockwork(names[which],rep);
 if(umount("/mnt"))die("clean unmount");
 ck(!syscall(SYS_delete_module,rust?"rust_ntfs":"ntfs3",0),"unload");drop();
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/sys",0755);mkdir("/mnt",0755);
 if(mount("devtmpfs","/dev","devtmpfs",0,NULL)&&errno!=EBUSY)die("devtmpfs");
 if(mount("proc","/proc","proc",0,NULL))die("proc");
 if(mount("sysfs","/sys","sysfs",0,NULL))die("sysfs");
 static const int order[6][3]={{0,1,2},{1,2,0},{2,0,1},{0,2,1},{2,1,0},{1,0,2}};
 for(int rep=0;rep<6;rep++)for(int i=0;i<3;i++)variant(order[rep][i],rep);
 puts("PREFIXBLOCKBENCH_GUEST=PASS");stop(1);
}
