/* SPDX-License-Identifier: GPL-2.0-only */
/* Equal ordinary data-write/append/truncate/fsync workload on guest images. */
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
#define B 4096
#ifndef SMALL_CASE
#error explicit case required
#endif
static const char *path="/mnt/sandbox/alloc.txt";
static unsigned char expected[4*B],buf[4*B],input[4*B];
static size_t oldsize,newsize,off,len;
static void stop(int good){printf("SMALL_WRITE_BENCH=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static unsigned long long now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))stop(0);return (unsigned long long)t.tv_sec*1000000000ULL+t.tv_nsec;}
struct io_stats{unsigned long long r,w,sectors,flush,read_ms,write_ms,flush_ms;};
static struct io_stats iostats(void){FILE*f=fopen("/proc/diskstats","r");char line[512],name[32];struct io_stats out={0};unsigned maj,min;unsigned long long v[17];if(!f)stop(0);
 while(fgets(line,sizeof(line),f)){int n=sscanf(line,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",&maj,&min,name,&v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7],&v[8],&v[9],&v[10],&v[11],&v[12],&v[13],&v[14],&v[15],&v[16]);if(n==20&&!strcmp(name,"vda")){out=(struct io_stats){.r=v[0],.w=v[4],.sectors=v[6],.flush=v[15],.read_ms=v[3],.write_ms=v[7],.flush_ms=v[16]};fclose(f);return out;}}fclose(f);stop(0);return out;}
static void baseline(void){memset(expected,0,sizeof(expected));
#if SMALL_CASE <=4
 memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);oldsize=708;
#if SMALL_CASE >=3
 memcpy(expected+4090,"CROSS-BOUNDARY!",15);memcpy(expected+4093,"SPAN123",7);oldsize=4105;
#endif
#else
 memcpy(expected,"base",4);oldsize=3*B+333;memcpy(expected+oldsize-12,"DIRECT-BULK!",12);
#endif
#if SMALL_CASE==1
 len=300;off=oldsize;newsize=oldsize+len;
#elif SMALL_CASE==2
 off=0;len=5000;newsize=len;
#elif SMALL_CASE==3
 off=oldsize;len=1024;newsize=oldsize+len;
#elif SMALL_CASE==4
 off=0;len=9000;newsize=len;
#elif SMALL_CASE==5
 off=len=0;newsize=4417;
#elif SMALL_CASE==6
 off=B;len=B;newsize=oldsize;
#else
#error unknown ordinary workload
#endif
 for(size_t i=0;i<len;i++)input[i]=(unsigned char)((i*29+17)%251+1);
}
static unsigned long long verify(size_t size){int fd=open(path,O_RDONLY);ck(fd>=0,"open benchmark file");struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"exact file size");ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"exact logical bytes");ck(pread(fd,buf,1,size)==0,"EOF exact");close(fd);return (unsigned long long)st.st_blocks;}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/proc",0755);ck(!mount("proc","/proc","proc",0,NULL),"disk statistics proc");ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#ifdef SMALL_BENCH_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock native RW");
#else
 module("/rust_ntfs.ko");
#ifdef SMALL_BENCH_BATCH
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_batch_alloc"),"Rust ordered batch explicit journal RW");
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"Rust serial explicit journal RW");
#endif
#endif
 baseline();ck(verify(oldsize)==((oldsize+B-1)/B)*8,"identical initial allocation");
 struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==B,"statfs before");
 int flags=O_RDWR|O_DSYNC;
#if SMALL_CASE==1 || SMALL_CASE==3
 flags|=O_APPEND;
#endif
 int fd=open(path,flags);ck(fd>=0&&!syncfs(fd),"FD and prior sync");
 struct io_stats io0=iostats();unsigned long long start=now();
#if SMALL_CASE==1 || SMALL_CASE==3
 int rc=write(fd,input,len)==(ssize_t)len?0:-1;
#elif SMALL_CASE==5
 int rc=ftruncate(fd,newsize);
#else
 int rc=pwrite(fd,input,len,off)==(ssize_t)len?0:-1;
#endif
 unsigned long long op=now();if(!rc)rc=fsync(fd);unsigned long long fs=now();if(!rc)rc=syncfs(fd);unsigned long long end=now();struct io_stats io1=iostats();
 ck(!rc,"successful ordinary operation and durability APIs");ck(io1.r>=io0.r&&io1.w>=io0.w&&io1.sectors>=io0.sectors&&io1.flush>=io0.flush&&io1.read_ms>=io0.read_ms&&io1.write_ms>=io0.write_ms&&io1.flush_ms>=io0.flush_ms,"monotonic block stats");
 printf("SMALL_BENCH_NS=%llu\nOP_NS=%llu\nFSYNC_NS=%llu\nSYNCFS_NS=%llu\nREAD_IOS=%llu\nWRITE_IOS=%llu\nWRITE_SECTORS=%llu\nFLUSH_IOS=%llu\nREAD_IO_MS=%llu\nWRITE_IO_MS=%llu\nFLUSH_IO_MS=%llu\n",end-start,op-start,fs-op,end-fs,io1.r-io0.r,io1.w-io0.w,io1.sectors-io0.sectors,io1.flush-io0.flush,io1.read_ms-io0.read_ms,io1.write_ms-io0.write_ms,io1.flush_ms-io0.flush_ms);close(fd);
 if(len)memcpy(expected+off,input,len);
 unsigned long long actual=verify(newsize);printf("FINAL_ST_BLOCKS=%llu\n",actual);ck(!umount("/mnt"),"clean writer unmount");
#ifdef SMALL_BENCH_NATIVE
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native writer");
#else
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust writer");
#endif
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"fresh stock native RO remount");ck(verify(newsize)==actual,"stock same physical allocation");ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);}
