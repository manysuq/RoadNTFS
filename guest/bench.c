/* SPDX-License-Identifier: GPL-2.0-only */
/* Apples-to-apples read-only benchmark in a disposable QEMU guest. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#define MIB (1024UL*1024)
static void stop(int ok) { printf("BENCH_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void die(const char *msg) { perror(msg); stop(0); }
static void check(int ok,const char *label) { if(!ok){fprintf(stderr,"FAIL: %s\n",label);stop(0);} printf("PASS: %s\n",label); }
static void load(const char *path){int fd=open(path,O_RDONLY);if(fd<0||syscall(SYS_finit_module,fd,"",0))die(path);close(fd);}
static void drop(void){sync();int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);if(fd<0||write(fd,"3\n",2)!=2)die("guest drop_caches");close(fd);}
static double now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))die("clock");return t.tv_sec*1000.0+t.tv_nsec/1000000.0;}
static void path(char *out,size_t cap,const char *root,const char *relative){int n=snprintf(out,cap,"%s/%s",root,relative);if(n<0||(size_t)n>=cap)die("path length");}
static void verb(const char *driver,const char *test,const char *cache,int rep,double elapsed,uint64_t units,uint64_t check_sum){
 printf("BENCH driver=%s workload=%s cache=%s rep=%d ms=%.3f units=%llu sum=%llu\n",driver,test,cache,rep,elapsed,(unsigned long long)units,(unsigned long long)check_sum);
}
static unsigned char buffer[MIB];
static void seq_read(const char *root,const char *driver,const char *cache,int rep){
 char p[256];path(p,sizeof(p),root,"bench.bin");double start=now();int fd=open(p,O_RDONLY);if(fd<0)die(p);uint64_t total=0,sum=0;
 for(;;){ssize_t n=read(fd,buffer,sizeof(buffer));if(n<0)die("sequential read");if(!n)break;total+=n;sum+=buffer[0]+buffer[n-1];}
 close(fd);if(total!=64*MIB)die("sequential length");verb(driver,"seq64MiB",cache,rep,now()-start,total,sum);
}
static void random_read(const char *root,const char *driver,const char *cache,int rep){
 char p[256];path(p,sizeof(p),root,"bench.bin");double start=now();int fd=open(p,O_RDONLY);if(fd<0)die(p);uint64_t sum=0;uint32_t rand=0x5ca1ab1eU;
 for(unsigned i=0;i<2048;i++){rand=rand*1664525U+1013904223U;off_t off=(off_t)(rand%16384)*4096;
  if(pread(fd,buffer,4096,off)!=4096)die("random pread");
  sum+=buffer[0]+buffer[4095];}
 close(fd);verb(driver,"random4KiB",cache,rep,now()-start,2048,sum);
}
static void list_dir(const char *root,const char *driver,const char *cache,int rep){
 char p[256];path(p,sizeof(p),root,"wide");double start=now();uint64_t count=0,sum=0;
 for(unsigned j=0;j<10;j++){DIR*d=opendir(p);if(!d)die(p);struct dirent*e;errno=0;
  while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;count++;sum+=strlen(e->d_name);}
  if(errno)die("readdir");
  closedir(d);}
 if(count!=1800)die("wide directory count");
 verb(driver,"list180x10",cache,rep,now()-start,count,sum);
}
static void metadata(const char *root,const char *driver,const char *cache,int rep,int reading){
 char p[256],rel[100];double start=now();uint64_t sum=0;
 for(unsigned i=0;i<180;i++){snprintf(rel,sizeof(rel),"wide/entry-%03u-long-name.txt",i);path(p,sizeof(p),root,rel);
  if(reading){int fd=open(p,O_RDONLY);if(fd<0)die(p);ssize_t n=read(fd,buffer,128);if(n<=0)die("small read");char expected[64];int expected_len=snprintf(expected,sizeof(expected),"Indexed directory record %03u\n",i);
   if(n!=expected_len||memcmp(buffer,expected,n))die("small content");
   sum+=n;close(fd);}
  else {struct stat st;if(stat(p,&st))die(p);sum+=st.st_size;}}
 verb(driver,reading?"small180":"stat180",cache,rep,now()-start,180,sum);
}
static void same_workloads(const char *root,const char *driver,int rep){
 drop();seq_read(root,driver,"cold",rep);seq_read(root,driver,"warm",rep);
 drop();random_read(root,driver,"cold",rep);random_read(root,driver,"warm",rep);
 drop();list_dir(root,driver,"cold",rep);list_dir(root,driver,"warm",rep);
 drop();metadata(root,driver,"cold",rep,0);metadata(root,driver,"warm",rep,0);
 drop();metadata(root,driver,"cold",rep,1);metadata(root,driver,"warm",rep,1);
}
static void command(char *const argv[]){pid_t p=fork();if(p<0)die("fork");if(!p){execv(argv[0],argv);perror(argv[0]);_exit(127);}int status;if(waitpid(p,&status,0)<0||!WIFEXITED(status)||WEXITSTATUS(status))die(argv[0]);}
static void hashes(const char *root,const char *sparse){
 char a[256],b[256],c[256],d[256],e[256];
 path(a,sizeof(a),root,"bench.bin");path(b,sizeof(b),root,"fragment.bin");path(c,sizeof(c),root,"docs/子目录/данные.txt");path(d,sizeof(d),root,"docs/Grüße.txt");path(e,sizeof(e),sparse,"sparse.bin");
 char *args[]={"/usr/bin/sha256sum",a,b,c,d,e,NULL};command(args);
 int fd=open(e,O_RDONLY);if(fd<0)die(e);
 if(pread(fd,buffer,4096,0)!=4096||buffer[0]!='X')die("sparse allocated cluster");
 if(pread(fd,buffer,4096,4096)!=4096)die("sparse hole read");
 for(unsigned i=0;i<4096;i++)if(buffer[i])die("sparse hole not zero");
 close(fd);
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/rust",0755);mkdir("/native",0755);mkdir("/sparse-rust",0755);mkdir("/sparse-native",0755);
 if(mount("devtmpfs","/dev","devtmpfs",0,NULL)&&errno!=EBUSY)die("devtmpfs");
 if(mount("proc","/proc","proc",0,NULL))die("proc");
 load("/rust_ntfs.ko");load("/ntfs3.ko");
 if(mount("/dev/vda","/rust","rustntfs",MS_RDONLY,NULL))die("rust complex mount");
 if(mount("/dev/vdb","/native","ntfs3",MS_RDONLY,"iocharset=utf8"))die("native complex mount");
 if(mount("/dev/vdc","/sparse-rust","rustntfs",MS_RDONLY,NULL))die("rust sparse mount");
 if(mount("/dev/vdd","/sparse-native","ntfs3",MS_RDONLY,"iocharset=utf8"))die("native sparse mount");
 for(int rep=0;rep<3;rep++){
  if(rep%2){same_workloads("/native","ntfs3",rep);same_workloads("/rust","rustntfs",rep);}
  else {same_workloads("/rust","rustntfs",rep);same_workloads("/native","ntfs3",rep);}
 }
 hashes("/rust","/sparse-rust");hashes("/native","/sparse-native");
 int fd=open("/rust/DOCS/子目录/ДАННЫЕ.TXT",O_RDONLY);check(fd>=0,"nested case-fold and Unicode");close(fd);
 fd=open("/rust/docs/GRÜßE.TXT",O_RDONLY);check(fd>=0,"non-ASCII UpCase lookup");close(fd);
 fd=open("/rust/bench.bin",O_RDONLY);if(fd<0)die("mmap open");
 unsigned char *map=mmap(NULL,4096,PROT_READ,MAP_PRIVATE,fd,0);check(map!=MAP_FAILED&&map[17]==(17*37)%251,"page-cache mmap");
 munmap(map,4096);close(fd);
 if(umount("/sparse-rust")||umount("/sparse-native")||umount("/rust")||umount("/native"))die("umount");
 check(syscall(SYS_delete_module,"rust_ntfs",0)==0,"rust module unload");
 check(syscall(SYS_delete_module,"ntfs3",0)==0,"native module unload");
 stop(1);
}
