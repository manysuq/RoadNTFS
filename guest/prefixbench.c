/* SPDX-License-Identifier: GPL-2.0-only */
/* Larger matched directory workloads; exact content and name-set checks. */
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
static void sample(const char *driver,const char *work,const char *cache,int rep,double elapsed,uint64_t units,uint64_t sum){
 printf("DIRBENCH driver=%s workload=%s cache=%s rep=%d ms=%.3f units=%llu sum=%llu\n",driver,work,cache,rep,elapsed,(unsigned long long)units,(unsigned long long)sum);
}
static uint64_t list(const char *dir,unsigned count){
 unsigned char found[HUGE]={0};DIR*d=opendir(dir);if(!d)die(dir);struct dirent*e;uint64_t total=0;errno=0;
 while((e=readdir(d))){
  if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
  unsigned i;char check[80];ck(sscanf(e->d_name,"directory-item-%4u-extended-name.txt",&i)==1&&i<count,"valid listed index");
  snprintf(check,sizeof(check),"directory-item-%04u-extended-name.txt",i);
  ck(!strcmp(e->d_name,check)&&!found[i],"exact name and no duplicates");found[i]=1;total+=i+strlen(e->d_name);
 }
 if(errno)die("readdir");
 for(unsigned i=0;i<count;i++)ck(found[i],"all expected names listed");
 closedir(d);return total;
}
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
static void workload(const char *root,const char *driver,int rep){
 char path[256];snprintf(path,sizeof(path),"%s/huge",root);
 drop();
 for(int warm=0;warm<2;warm++){double t=now();uint64_t sum=0;for(int i=0;i<3;i++)sum+=list(path,HUGE);sample(driver,"huge_list1200x3",warm?"warm":"cold",rep,now()-t,3*HUGE,sum);}
 for(int read=0;read<2;read++){
  drop();
  for(int warm=0;warm<2;warm++){
   double t=now();uint64_t sum=files(path,999,HUGE,read);
   sample(driver,read?"huge_small1200":"huge_stat1200",warm?"warm":"cold",rep,now()-t,HUGE,sum);
  }
 }
 // This visits enough distinct snapshots to exercise the per-mount budget;
 // every file and every name still has to be present if cache cannot allocate.
 drop();
 for(int warm=0;warm<2;warm++){
  double t=now();uint64_t sum=0;
  for(unsigned d=0;d<GROUPS;d++){
   snprintf(path,sizeof(path),"%s/many/group-%03u",root,d);sum+=list(path,SMALL);sum+=files(path,d,SMALL,0);
  }
  sample(driver,"many_list_stat4800",warm?"warm":"cold",rep,now()-t,2*GROUPS*SMALL,sum);
 }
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
static void diverse_workload(const char *root,const char *driver,int rep){
 for(int islong=0;islong<2;islong++)for(int reading=0;reading<2;reading++){
  drop();for(int warm=0;warm<2;warm++){
   double start=now();uint64_t sum=varied(root,islong,reading);const char *name=islong?(reading?"longprefix_small200":"longprefix_stat200"):(reading?"varied_small1200":"varied_stat1200");sample(driver,name,warm?"warm":"cold",rep,now()-start,islong?200:1200,sum);
  }
 }
}
static void variant(int which,int rep){
 const char *names[]={"word-base","prefix-cache","ntfs3"};
 const char *mods[]={"/rust_ntfs_baseline.ko","/rust_ntfs.ko","/ntfs3.ko"};
 int rust=which<2;
 load(mods[which]);
 if(mount("/dev/vda","/mnt",rust?"rustntfs":"ntfs3",MS_RDONLY,rust?NULL:"iocharset=utf8"))die("readonly fixture mount");
 workload("/mnt",names[which],rep);
 diverse_workload("/mnt",names[which],rep);
 if(rust){int fd=open("/mnt/HUGE/DIRECTORY-ITEM-1199-EXTENDED-NAME.TXT",O_RDONLY);ck(fd>=0,"casefold exact file");close(fd);}
 if(umount("/mnt"))die("clean unmount");
 ck(!syscall(SYS_delete_module,rust?"rust_ntfs":"ntfs3",0),"unload");drop();
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/mnt",0755);
 if(mount("devtmpfs","/dev","devtmpfs",0,NULL)&&errno!=EBUSY)die("devtmpfs");
 if(mount("proc","/proc","proc",0,NULL))die("proc");
 static const int order[6][3]={{0,1,2},{1,2,0},{2,0,1},{0,2,1},{2,1,0},{1,0,2}};
 for(int rep=0;rep<6;rep++)for(int i=0;i<3;i++)variant(order[rep][i],rep);
 puts("PREFIXBENCH_GUEST=PASS");stop(1);
}
