/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated QEMU PID1. No path or device input and no host mounting. */
#define _GNU_SOURCE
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
#define S1(x) #x
#define S(x) S1(x)
#define BLK 4096
#define UNIT (32*BLK)
#define BYTES (128*UNIT)
#define COMMON ",experimental_redo_epoch,experimental_redo_packed,experimental_redo_buffered,experimental_redo_buffered_arena,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_buffered_full_page"
static unsigned char expected[BYTES], chunk[UNIT];
static void end(int ok) { printf("ARENA_CLOUD_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(NULL); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int v, const char *why) { if(!v){printf("FAIL %s errno=%d (%s)\n",why,errno,strerror(errno));end(0);} }
static void module(const char *p){int fd=open(p,O_RDONLY);check(fd>=0,"open module");int rc=syscall(SYS_finit_module,fd,strstr(p,"rust_ntfs")?"arena_phase_io=" S(ARENA_IO_VALUE) " arena_kernel_crc=" S(ARENA_CRC_VALUE) " arena_trace=" S(ARENA_TRACE_VALUE) " arena_sliced_crc=" S(ARENA_SLICED_VALUE) " arena_owned_snapshot=" S(ARENA_OWNED_VALUE) :"",0);check(rc==0,p);close(fd);}
static uint64_t ns(void){struct timespec t;check(!clock_gettime(CLOCK_MONOTONIC,&t),"clock");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void verify(void){int fd=open("/mnt/stream.bin",O_RDONLY);check(fd>=0,"readback");struct stat st;check(!fstat(fd,&st)&&st.st_size==BYTES,"size");for(size_t i=0;i<BYTES;i+=UNIT){check(pread(fd,chunk,UNIT,i)==UNIT,"read unit");check(!memcmp(chunk,expected+i,UNIT),"byte equality");}check(!pread(fd,chunk,1,BYTES),"eof");check(!close(fd),"close read");}
#if defined(ARENA_SWAPCUT) || defined(ARENA_SWAPRECOVER)
#define TAIL_SIZE 255123
static const off_t chan[2]={17*BLK,261*BLK};
static void mutate(void){for(size_t i=0;i<2;++i)for(size_t j=0;j<BLK;++j)expected[chan[i]+j]^=0x5d+i;}
static void check_tail(int post) {
 unsigned char t[777];int fd=open("/mnt/tail.bin",O_RDONLY);check(fd>=0,"tail r");
 check(pread(fd,t,sizeof(t),TAIL_SIZE-sizeof(t))==sizeof(t),"tail pread");
 for(size_t j=0;j<sizeof(t);++j){size_t i=TAIL_SIZE-sizeof(t)+j;
 check(t[j]==(post?(j*23+3)%251:(i*37+(i>>9)+13)%251),"tail content");}check(!close(fd),"tail close");
}
#endif
#if ARENA_BUDGET_VALUE
/* Independent kernel whole-disk counters for this single-purpose guest.
 * Do not interpret these as host-drive write amplification. */
struct budget {unsigned long long rd,wr,sec,flush;};
static struct budget disk_budget(void) {
 FILE *fp=fopen("/proc/diskstats","r");check(fp!=NULL,"open diskstats");
 char line[1024],name[48];struct budget r={0};
 while(fgets(line,sizeof(line),fp)){
  int major,minor;unsigned long long v[17];
  int n=sscanf(line,"%d %d %47s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",
    &major,&minor,name,&v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7],&v[8],&v[9],&v[10],&v[11],&v[12],&v[13],&v[14],&v[15],&v[16]);
  if(n==20&&!strcmp(name,"vda")){r.rd=v[2];r.wr=v[4];r.sec=v[6];r.flush=v[15];fclose(fp);return r;}
 }
 fclose(fp);check(0,"no whole virtio diskstats row");return r;
}
static void budget_delta(const char *phase,struct budget a,struct budget b) {
 check(b.wr>=a.wr && b.sec>=a.sec && b.rd>=a.rd && b.flush>=a.flush,"monotonic diskstats");
 printf("ARENA_DISK phase=%s read_sectors=%llu completed_writes=%llu write_sectors=%llu flushes=%llu\n",phase,b.rd-a.rd,b.wr-a.wr,b.sec-a.sec,b.flush-a.flush);
}
#endif
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");check(!mount("proc","/proc","proc",0,NULL),"proc");
 uint64_t x=UINT64_C(0xb037295dc3a4e1f1);for(size_t i=0;i<BYTES;i+=8){x^=x>>12;x^=x<<25;x^=x>>27;uint64_t v=x*UINT64_C(2685821657736338717);memcpy(expected+i,&v,8);}
#if defined(ARENA_NATIVE)
 module("/ntfs3.ko");check(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"native mount");
#else
 module("/rust_ntfs.ko");
#if defined(ARENA_REFUSE)
 errno=0;int mr=mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async" COMMON);
 int e=errno;printf("ARENA_MEDIA_REFUSAL rc=%d errno=%d\n",mr,e);
 check(mr==-1 && (e==EUCLEAN||e==EIO),"bad ACTIVE payload/description must refuse before HOME");
 end(1);
#elif defined(ARENA_RECOVER) || defined(ARENA_OLD) || defined(ARENA_SWAPRECOVER)
 check(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async" COMMON),"arena recovery");
#else
 check(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init" COMMON),"arena init");
#endif
#endif
#if !defined(ARENA_RECOVER) && !defined(ARENA_OLD) && !defined(ARENA_SWAPRECOVER)
 int fd=open("/mnt/stream.bin",O_RDWR);check(fd>=0,"stream");int flags=fcntl(fd,F_GETFL);check(flags>=0&&!(flags&(O_SYNC|O_DIRECT|O_APPEND)),"ordinary fd");
#if ARENA_BUDGET_VALUE
 struct budget initial=disk_budget();
#endif
 uint64_t a=ns();for(size_t i=0;i<BYTES;i+=UNIT){check(pwrite(fd,expected+i,UNIT,i)==UNIT,"full write");}uint64_t b=ns();
#ifdef ARENA_LOGFAIL
 errno=0;int fr=fsync(fd);printf("ARENA_LOG_EIO rc=%d errno=%d\n",fr,errno);
 check(fr==-1&&errno==EIO,"failed WAL must not acknowledge fsync");puts("ARENA_LOG_EIO_CUT");for(;;)pause();
#endif
 check(!fsync(fd),"fsync");uint64_t c=ns();
#if ARENA_BUDGET_VALUE
 struct budget acknowledged=disk_budget();
#endif
#ifdef ARENA_SWAPCUT
 int reader=open("/mnt/stream.bin",O_RDONLY);check(reader>=0,"earlier reader open");
 mutate();
 for(size_t j=0;j<2;++j)check(pwrite(fd,expected+chan[j],BLK,chan[j])==BLK,"two separated pages");
 check(!fsync(fd),"second fsync");
 check(!posix_fadvise(fd,0,BYTES,POSIX_FADV_DONTNEED),"drop clean logical pages");
 for(size_t j=0;j<2;++j)check(pread(reader,chunk,BLK,chan[j])==BLK&&!memcmp(chunk,expected+chan[j],BLK),"existing reader sees latest overlay");
 check_tail(0);
 int t=open("/mnt/tail.bin",O_RDWR);check(t>=0,"tail open");
 unsigned char tq[777];for(size_t j=0;j<sizeof(tq);++j)tq[j]=(j*23+3)%251;
 check(pwrite(t,tq,sizeof(tq),TAIL_SIZE-sizeof(tq))==sizeof(tq),"partial EOF overwrite");
 check(!fsync(t),"other owner fsync");check(!posix_fadvise(t,0,0,POSIX_FADV_DONTNEED),"drop clean tail");check_tail(1);
 puts("ARENA_REUSE_ACK_CUT");for(;;)pause();
#endif
#ifdef ARENA_CUT
 puts("ARENA_FSYNC_ACK_CUT");for(;;)pause();
#endif
 check(!close(fd),"close writer");
#elif defined(ARENA_SWAPRECOVER)
 mutate();verify();check_tail(1);
#elif defined(ARENA_RECOVER)
 verify();
#endif
 check(!umount("/mnt"),"drain");
#ifdef ARENA_HOMEFAIL
 /* Linux kill_sb cannot return an error through umount(2). The host must
  * see the driver's unclean unmount error and independently prove ACTIVE. */
 puts("ARENA_HOME_EIO_CUT");for(;;)pause();
#endif
#if !defined(ARENA_RECOVER) && !defined(ARENA_OLD) && !defined(ARENA_SWAPRECOVER)
#if ARENA_BUDGET_VALUE
 struct budget final=disk_budget();budget_delta("through_ack",initial,acknowledged);budget_delta("drain",acknowledged,final);
#endif
 uint64_t d=ns();printf("ARENA_TIME acceptance_ns=%llu fsync_ns=%llu drain_ns=%llu total_ns=%llu\n",(unsigned long long)(b-a),(unsigned long long)(c-b),(unsigned long long)(d-c),(unsigned long long)(d-a));
#endif
#ifdef ARENA_NATIVE
 check(!syscall(SYS_delete_module,"ntfs3",0),"unload native writer");
#else
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload arena");
#endif
 module("/ntfs3.ko");check(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native read after drain");
#ifndef ARENA_OLD
 verify();
#endif
#ifdef ARENA_SWAPRECOVER
 check_tail(1);
#endif
 check(!umount("/mnt"),"unmount native");end(1);
}
