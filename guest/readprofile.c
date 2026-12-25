/* SPDX-License-Identifier: GPL-2.0-only */
/* Profile ordinary VFS readonly paths and slab pressure inside private guest. */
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
static void setting(const char *p,const char *s){int fd=open(p,O_WRONLY|O_TRUNC);if(fd<0)die(p);size_t n=strlen(s);if(write(fd,s,n)!=(ssize_t)n)die(p);close(fd);}
static void slab(const char *driver,const char *phase){
 FILE *f=fopen("/proc/slabinfo","r");if(!f)die("slabinfo");char line[512],name[128];unsigned long long active,total,sz,bytes=0,k4k=0,k1k=0,small=0,inodes=0,dentries=0;
 while(fgets(line,sizeof(line),f)){
  if(sscanf(line,"%127s %llu %llu %llu",name,&active,&total,&sz)!=4)continue;
  if(!strncmp(name,"kmalloc",7)){bytes+=active*sz;if(sz==4096)k4k+=active;if(sz==1024)k1k+=active;if(sz<=128)small+=active*sz;}
  if(!strcmp(name,"inode_cache"))inodes=active;
  if(!strcmp(name,"dentry"))dentries=active;
 }
 fclose(f);printf("READPROFILE_SLAB driver=%s phase=%s kmalloc_active_bytes=%llu kmalloc4k_active=%llu kmalloc1k_active=%llu kmalloc_small_bytes=%llu inode_active=%llu dentry_active=%llu\n",driver,phase,bytes,k4k,k1k,small,inodes,dentries);
}
static uint64_t all_files(int reading){char path[256];uint64_t sum=files("/mnt/huge",999,HUGE,reading);for(unsigned d=0;d<GROUPS;d++){snprintf(path,sizeof(path),"/mnt/many/group-%03u",d);sum+=files(path,d,SMALL,reading);}return sum;}
static void stats(const char *driver,const char *phase,const char *needle){char p[128],line[512];unsigned found=0;for(int cpu=0;cpu<2;cpu++){
 snprintf(p,sizeof(p),"/trace/trace_stat/function%d",cpu);FILE*f=fopen(p,"r");if(!f)die(p);while(fgets(line,sizeof(line),f)){
  if(!strstr(line,needle))continue;
  printf("READPROFILE_STAT driver=%s phase=%s cpu=%d %s",driver,phase,cpu,line);found++;
 }fclose(f);
 }ck(found>0,"filesystem function profiler produced records");}
static void phase(const char *driver,const char *name,int reading,const char *needle){
 setting("/trace/function_profile_enabled","1\n");double t=now();uint64_t sum=all_files(reading);double elapsed=now()-t;
 setting("/trace/function_profile_enabled","0\n");printf("READPROFILE_WORK driver=%s phase=%s files=6000 sum=%llu traced_ms=%.3f\n",driver,name,(unsigned long long)sum,elapsed);stats(driver,name,needle);slab(driver,name);
}
static void driver(const char *name,int rust){
 load(rust?"/rust_ntfs.ko":"/ntfs3.ko");if(mount("/dev/vda","/mnt",rust?"rustntfs":"ntfs3",MS_RDONLY,rust?NULL:"iocharset=utf8"))die("readonly fixture mount");
 setting("/trace/set_ftrace_filter",rust?"rntfs_*\n":"ntfs_*\n");drop();slab(name,"before");
 phase(name,"cold_stat",0,rust?"rntfs_":"ntfs_");phase(name,"warm_stat",0,rust?"rntfs_":"ntfs_");
 phase(name,"first_read",1,rust?"rntfs_":"ntfs_");phase(name,"warm_read",1,rust?"rntfs_":"ntfs_");
 setting("/trace/set_ftrace_filter","\n");if(umount("/mnt"))die("clean unmount");ck(!syscall(SYS_delete_module,rust?"rust_ntfs":"ntfs3",0),"unload");drop();
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/trace",0755);mkdir("/mnt",0755);
 if(mount("devtmpfs","/dev","devtmpfs",0,NULL)&&errno!=EBUSY)die("devtmpfs");
 if(mount("proc","/proc","proc",0,NULL))die("proc");
 if(mount("tracefs","/trace","tracefs",0,NULL))die("tracefs");
 driver("rustntfs",1);driver("ntfs3",0);puts("READPROFILE_GUEST=PASS");stop(1);
}
