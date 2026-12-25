/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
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
#define ROOT "/mnt/sandbox/"
#define FILES 170
static void stop(int good){printf("INDEXBATCH_BENCH=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static uint64_t now(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC_RAW,&t),"clock");return (uint64_t)t.tv_sec*1000000000ull+t.tv_nsec;}
static void metric(const char *driver,const char *phase,unsigned n,uint64_t ns){printf("BENCH %s %s %u %" PRIu64 "\n",driver,phase,n,ns);}
static void verify(void){DIR*d=opendir(ROOT);ck(d!=NULL,"verify sandbox");unsigned seen[FILES]={0},count=0;struct dirent*e;while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;unsigned i;int end=0;char exp[32];ck(sscanf(e->d_name,"item-%u.txt%n",&i,&end)==1&&end&&e->d_name[end]==0&&i<FILES,"expected numeric name");snprintf(exp,sizeof(exp),"item-%03u.txt",i);ck(!strcmp(exp,e->d_name)&&!seen[i]++,"unique exact name");count++;}closedir(d);ck(count==FILES,"all 170 names");for(unsigned i=0;i<FILES;i++){char p[64];struct stat st;snprintf(p,sizeof(p),ROOT "item-%03u.txt",i);ck(!stat(p,&st)&&S_ISREG(st.st_mode)&&st.st_size==0,"exact empty file");}}
static void run_driver(int variant){
 int rust=variant!=2;const char *name=variant==0?"batched":variant==1?"baseline":"ntfs3"; const char *dev=variant==0?"/dev/vda":variant==1?"/dev/vdb":"/dev/vdc";
 module(variant==0?"/rust_ntfs.ko":variant==1?"/rust_ntfs_old.ko":"/ntfs3.ko");
 ck(!mount(dev,"/mnt",rust?"rustntfs":"ntfs3",0,rust?"experimental_journal_init":"iocharset=utf8"),"rw mount");
 int d=open(ROOT,O_RDONLY|O_DIRECTORY);ck(d>=0,"open sandbox");uint64_t start=now();
 for(unsigned i=0;i<20;i++){char p[64];snprintf(p,sizeof(p),ROOT "temp-%02u",i);ck(!mkdir(p,0755)&&!syncfs(d),"control mkdir+syncfs");ck(!rmdir(p)&&!syncfs(d),"control rmdir+syncfs");}
 metric(name,"control_mkdir_rmdir",40,now()-start);
 uint64_t total=0,allocated=0;unsigned offset=0;
 for(unsigned phase=0;phase<5;phase++){
  start=now();for(unsigned i=0;i<34;i++){char p[64];snprintf(p,sizeof(p),ROOT "item-%03u.txt",offset++);int fd=open(p,O_CREAT|O_EXCL|O_RDWR,0644);if(fd<0)fprintf(stderr,"create number=%u\n",offset-1);ck(fd>=0,"create file");ck(!fsync(fd)&&!close(fd)&&!syncfs(d),"explicit durable creation");}
  uint64_t ns=now()-start;char tag[32];snprintf(tag,sizeof(tag),"create_chunk_%u",phase);metric(name,tag,34,ns);total+=ns;if(phase)allocated+=ns;
 }
 metric(name,"create_total",FILES,total);metric(name,"create_later_136",136,allocated);
 verify();ck(!close(d)&&!umount("/mnt"),"clean unmount");ck(!syscall(SYS_delete_module,rust?"rust_ntfs":"ntfs3",0),"unload");
 module("/ntfs3.ko");ck(!mount(dev,"/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native verification mount");verify();ck(!umount("/mnt"),"native verification unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");printf("VERIFY %s PASS\n",name);
}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if BENCH_ROTATION==0
run_driver(0);run_driver(1);run_driver(2);
#elif BENCH_ROTATION==1
run_driver(1);run_driver(2);run_driver(0);
#else
run_driver(2);run_driver(0);run_driver(1);
#endif
stop(1);}
