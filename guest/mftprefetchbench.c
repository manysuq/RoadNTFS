/* SPDX-License-Identifier: GPL-2.0-only */
/* Ordinary MFT access order and physical guest read-sector comparison. */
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
static void stop(int good){printf("MFTPREFETCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void load(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static double now(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC,&t),"clock_gettime");return t.tv_sec*1000+t.tv_nsec/1000000.0;}
static void drop(void){sync();int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);ck(fd>=0&&write(fd,"3\n",2)==2,"drop guest cache");close(fd);}
static unsigned long long sectors(void){FILE*f=fopen("/sys/block/vda/stat","r");ck(f!=NULL,"guest block stats");unsigned long long a,b,c;ck(fscanf(f,"%llu %llu %llu",&a,&b,&c)==3,"block stat values");fclose(f);return c;}
static uint64_t files(int varied,int random,int reading,int rep){char p[256],b[80],want[80];uint64_t total=0;unsigned visited[N]={0};
 for(unsigned i=0;i<N;i++){
  // 437 coprime to 1200; changing the offset per repetition preserves a
  // complete non-repeating permutation, deliberately non-sequential MFT IO.
  unsigned j=random?(i*437u+13u+(unsigned)rep*71u)%N:i;ck(!visited[j]++,"every file visited exactly once");int n;
  if(varied){snprintf(p,sizeof(p),"/mnt/varied/%c-%04u-%08x.txt",'a'+(j%26),j,j*2654435761u);n=snprintf(want,sizeof(want),"prefix-fixture=0 entry=%04u data\n",j);}
  else{snprintf(p,sizeof(p),"/mnt/huge/directory-item-%04u-extended-name.txt",j);n=snprintf(want,sizeof(want),"directory=999 entry=%04u synthetic data\n",j);}
  if(reading){int fd=open(p,O_RDONLY);ck(fd>=0,p);ssize_t r=read(fd,b,sizeof(b));close(fd);ck(r==n&&!memcmp(b,want,n),"exact ordinary content");total+=r;}
  else{struct stat s;ck(!stat(p,&s)&&s.st_size==n&&S_ISREG(s.st_mode),"exact ordinary metadata");total+=s.st_size;}
 }return total;
}
static void workloads(const char *driver,int rep){
 for(int varied=0;varied<2;varied++)for(int random=0;random<2;random++)for(int reading=0;reading<2;reading++){
  drop();for(int warm=0;warm<2;warm++){
   unsigned long long before=sectors();double t=now();uint64_t sum=files(varied,random,reading,rep);double elapsed=now()-t;unsigned long long after=sectors();ck(after>=before,"monotonic guest read counter");
   printf("MFTBENCH driver=%s workload=%s_%s_%s cache=%s rep=%d ms=%.3f units=%u sum=%llu sectors=%llu\n",driver,varied?"varied":"common",random?"random":"seq",reading?"small":"stat",warm?"warm":"cold",rep,elapsed,N,(unsigned long long)sum,after-before);
  }
 }
}
static void variant(int which,int rep){const char *names[]={"baseline","reuse_attr","ntfs3"};const char *mods[]={"/rust_ntfs_baseline.ko","/rust_ntfs.ko","/ntfs3.ko"};int rust=which<2;
 load(mods[which]);ck(!mount("/dev/vda","/mnt",rust?"rustntfs":"ntfs3",MS_RDONLY,rust?NULL:"iocharset=utf8"),"readonly mount");workloads(names[which],rep);ck(!umount("/mnt"),"clean unmount");ck(!syscall(SYS_delete_module,rust?"rust_ntfs":"ntfs3",0),"unload");drop();
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/sys",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"proc");ck(!mount("sysfs","/sys","sysfs",0,NULL),"sysfs");
 static const int order[6][3]={{0,1,2},{1,2,0},{2,0,1},{0,2,1},{2,1,0},{1,0,2}};
 for(int rep=0;rep<6;rep++)for(int i=0;i<3;i++)variant(order[rep][i],rep);
 stop(1);
}
