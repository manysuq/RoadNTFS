/* SPDX-License-Identifier: GPL-2.0-only */
/* Ordinary readonly mount latency and post-mount file workload comparison. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define N 1200
static void stop(int good){printf("MOUNTREAD_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void load(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static double now(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC,&t),"clock_gettime");return t.tv_sec*1000+t.tv_nsec/1000000.0;}
static void drop(void){sync();int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);ck(fd>=0&&write(fd,"3\n",2)==2,"drop guest cache");close(fd);}
static unsigned long long sectors(void){FILE*f=fopen("/sys/block/vda/stat","r");ck(f!=NULL,"guest block stats");unsigned long long a,b,c;ck(fscanf(f,"%llu %llu %llu",&a,&b,&c)==3,"block stat values");fclose(f);return c;}
static uint64_t files(int reading){char path[256],b[80],want[80];uint64_t total=0;for(unsigned i=0;i<N;i++){
 snprintf(path,sizeof(path),"/mnt/huge/directory-item-%04u-extended-name.txt",i);int n=snprintf(want,sizeof(want),"directory=999 entry=%04u synthetic data\n",i);
 if(reading){int fd=open(path,O_RDONLY);ck(fd>=0,path);ssize_t r=read(fd,b,sizeof(b));close(fd);ck(r==n&&!memcmp(b,want,n),"exact ordinary content");total+=r;}else{struct stat s;ck(!stat(path,&s)&&s.st_size==n&&S_ISREG(s.st_mode),"exact ordinary metadata");total+=s.st_size;}
 }return total;}
static void sample(const char *driver,const char *work,int rep,double elapsed,unsigned long long sum,unsigned long long before,unsigned long long after){ck(after>=before,"monotonic block stats");printf("MOUNTBENCH driver=%s workload=%s rep=%d ms=%.3f sum=%llu sectors=%llu\n",driver,work,rep,elapsed,sum,after-before);}
static void variant(int which,int rep){const char *names[]={"base","single","batch","ntfs3"};const char *mods[]={"/rust_ntfs_baseline.ko","/rust_ntfs_single.ko","/rust_ntfs.ko","/ntfs3.ko"};int rust=which<3;
 load(mods[which]);drop();unsigned long long before=sectors();double t=now();ck(!mount("/dev/vda","/mnt",rust?"rustntfs":"ntfs3",MS_RDONLY,rust?NULL:"iocharset=utf8"),"readonly mount");double elapsed=now()-t;sample(names[which],"mount",rep,elapsed,0,before,sectors());
 for(int reading=0;reading<2;reading++){drop();before=sectors();t=now();uint64_t sum=files(reading);elapsed=now()-t;sample(names[which],reading?"small1200":"stat1200",rep,elapsed,(unsigned long long)sum,before,sectors());}
 ck(!umount("/mnt"),"clean unmount");ck(!syscall(SYS_delete_module,rust?"rust_ntfs":"ntfs3",0),"unload");drop();
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/sys",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"proc");ck(!mount("sysfs","/sys","sysfs",0,NULL),"sysfs");
 static const int order[8][4]={{0,1,2,3},{1,2,3,0},{2,3,0,1},{3,0,1,2},{3,2,1,0},{0,3,2,1},{1,0,3,2},{2,1,0,3}};
 for(int rep=0;rep<8;rep++)for(int i=0;i<4;i++)variant(order[rep][i],rep);
 stop(1);
}
