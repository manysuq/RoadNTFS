/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual durable unlink+syncfs benchmark, synthetic regular-file VM only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#include <dirent.h>
#define B 4096
#ifndef INR_N
#error cluster count required
#endif
static char path[96];
static unsigned char expected[12*B],buf[12*B];
static size_t size;
static void stop(int good){printf("INDEX_NR_BENCH=%s\nINDEX_NR_GUEST=%s\n",good?"PASS":"FAIL",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static unsigned long long now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))stop(0);return (unsigned long long)t.tv_sec*1000000000ULL+t.tv_nsec;}
struct io_stats{unsigned long long r,w,sectors,flush;};
static struct io_stats iostats(void){
 FILE*f=fopen("/proc/diskstats","r");char line[512],name[32];struct io_stats out={0};unsigned maj,min;unsigned long long v[17];if(!f)stop(0);
 while(fgets(line,sizeof(line),f)){
  int n=sscanf(line,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",&maj,&min,name,&v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7],&v[8],&v[9],&v[10],&v[11],&v[12],&v[13],&v[14],&v[15],&v[16]);
  if(n==20&&!strcmp(name,"vda")){out=(struct io_stats){.r=v[0],.w=v[4],.sectors=v[6],.flush=v[15]};fclose(f);return out;}
 }
 fclose(f);stop(0);return out;
}
static void verify(int absent){
 struct stat st;int fd=open(path,O_RDONLY);
 if(absent){ck(fd<0&&errno==ENOENT,"target missing");ck(stat(path,&st)<0&&errno==ENOENT,"lookup missing");}
 else{ck(fd>=0,"open benchmark target");ck(!fstat(fd,&st)&&st.st_size==(off_t)size&&st.st_blocks==(blkcnt_t)(INR_N*8),"exact original size and allocation");ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"exact content");ck(pread(fd,buf,1,size)==0,"original EOF");close(fd);}
 fd=open("/mnt/wideindex/entry-005",O_RDONLY);ck(fd>=0&&pread(fd,buf,sizeof(buf),0)==B,"mapped sibling retained");for(size_t i=0;i<B;i++)if(buf[i]!=(unsigned char)((i*17+23)%251+1))stop(0);close(fd);
 DIR*d=opendir("/mnt/wideindex");ck(d!=NULL,"open index directory");struct dirent*en;unsigned char seen[80]={0};
 while((en=readdir(d))){unsigned i;char tail;if(!strcmp(en->d_name,".")||!strcmp(en->d_name,".."))continue;if(sscanf(en->d_name,"entry-%3u%c",&i,&tail)!=1||i>=80||seen[i]++)stop(0);}
 closedir(d);for(unsigned i=0;i<80;i++)if(seen[i]!=(i==INR_N+4&&absent?0:1))stop(0);puts("PASS: all other 79 names exact");
}
static unsigned long long free_clusters(void){struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==B,"statfs");return (unsigned long long)st.f_bfree;}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/proc",0755);ck(!mount("proc","/proc","proc",0,NULL),"proc diskstats");ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#ifdef INR_BENCH_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native RW");
#else
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"Rust serial durable journal RW");
#endif
 snprintf(path,sizeof(path),"/mnt/wideindex/entry-%03u",INR_N+4);size=INR_N*B-(INR_N==8?37:0);for(size_t i=0;i<size;i++)expected[i]=(unsigned char)((i*17+INR_N*23)%251+1);
 /* Identical warm target, sibling, directory listing and statfs; do not
  * artificially compare a fresh cold mount to an already warm parser. */
 verify(0);unsigned long long before=free_clusters();int dirfd=open("/mnt/wideindex",O_RDONLY|O_DIRECTORY);ck(dirfd>=0&&!syncfs(dirfd),"complete warmup and prior sync");
 struct io_stats io0=iostats();unsigned long long start=now();int rc=unlink(path);unsigned long long un=now();if(!rc)rc=syncfs(dirfd);unsigned long long end=now();struct io_stats io1=iostats();
 ck(!rc,"successful unlink and durable syncfs");ck(io1.r>=io0.r&&io1.w>=io0.w&&io1.sectors>=io0.sectors&&io1.flush>=io0.flush,"monotonic block statistics");
 printf("UNLINK_BENCH_NS=%llu\nUNLINK_NS=%llu\nSYNCFS_NS=%llu\nREAD_IOS=%llu\nWRITE_IOS=%llu\nWRITE_SECTORS=%llu\nFLUSH_IOS=%llu\n",end-start,un-start,end-un,io1.r-io0.r,io1.w-io0.w,io1.sectors-io0.sectors,io1.flush-io0.flush);close(dirfd);
 verify(1);ck(!umount("/mnt"),"clean unmount after benchmark");
#ifdef INR_BENCH_NATIVE
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native writer");
#else
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust writer");
#endif
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"fresh native RO remount");verify(1);ck(free_clusters()==before+INR_N,"stock exact released cluster count");ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);
}
