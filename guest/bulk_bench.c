/* SPDX-License-Identifier: GPL-2.0-only */
/* Application-level durable ftruncate benchmark on identical synthetic clones. */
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
#define TARGET ((12-1)*B+333)
#define PATH "/mnt/sandbox/alloc.txt"
#ifdef BULK_BENCH_WRITE
#define OP_FIELD "PWRITE_NS"
#else
#define OP_FIELD "TRUNCATE_NS"
#endif
static unsigned char expected[12*B],buf[12*B];
static void stop(int good){printf("BULK_BENCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static unsigned long long now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))stop(0);return (unsigned long long)t.tv_sec*1000000000ULL+t.tv_nsec;}
struct io_stats { unsigned long long r, w, sectors, flush; };
static struct io_stats iostats(void){
 FILE *f=fopen("/proc/diskstats","r");char line[512],name[32];struct io_stats out={0};unsigned maj,min;unsigned long long v[17];if(!f)stop(0);
 while(fgets(line,sizeof(line),f)){
  int n=sscanf(line,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",&maj,&min,name,&v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7],&v[8],&v[9],&v[10],&v[11],&v[12],&v[13],&v[14],&v[15],&v[16]);
  if(n==20&&!strcmp(name,"vda")){out=(struct io_stats){.r=v[0],.w=v[4],.sectors=v[6],.flush=v[15]};fclose(f);return out;}
 }
 fclose(f);stop(0);return out;
}
/* Only the dedicated instrumented guest: normal console loglevel hides
 * KERN_INFO. Read the guest's own ring after timing, never a host log. */
static void dump_profile_records(void){
 int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);char buf[4096];ck(fd>=0,"guest kmsg profile records");(void)lseek(fd,0,SEEK_SET);unsigned seen=0;
 for(unsigned i=0;i<10000;i++){ssize_t n=read(fd,buf,sizeof(buf)-1);if(n<0&&(errno==EAGAIN||errno==EWOULDBLOCK))break;if(n<0&&errno==EPIPE)continue;if(n<=0)break;buf[n]=0;char *line=strstr(buf,"RNTFS_ALLOC_PROFILE phase=");if(line){fputs(line,stdout);if(n&&!strchr(line,'\n'))puts("");seen++;}}
 close(fd);ck(seen>=12,"all guest instrumentation records collected");
}
static unsigned long long verify(size_t sz){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open benchmark file verification");struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)sz,"benchmark logical size exact");ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)sz&&!memcmp(buf,expected,sz),"benchmark exact content");close(fd);return (unsigned long long)st.st_blocks;}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/proc",0755);ck(!mount("proc","/proc","proc",0,NULL),"disk statistics proc mount");ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#ifdef BULK_BENCH_NATIVE
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock RW benchmark");
#else
 module("/rust_ntfs.ko");
#ifdef BULK_BENCH_BATCH
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_batch_alloc")<0&&(errno==EINVAL||errno==EROFS),"batch modifier alone cannot enable writes");
 ck(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,"experimental_journal,experimental_batch_alloc")<0&&(errno==EINVAL||errno==EROFS),"batch modifier refused for read-only");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_batch_alloc,experimental_journal"),"Rust opt-in ordered batch durable benchmark");
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"Rust serial durable benchmark");
#endif
#endif
 memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);ck(verify(708)==8,"identical initial one-cluster input");
 struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==B,"statfs before");unsigned long long before=st.f_bfree;
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open benchmark FD");
#ifdef BULK_BENCH_WRITE
 for(size_t i=708;i<TARGET;i++)expected[i]=(unsigned char)((i*29+17)%251+1);
#endif
 struct io_stats io0=iostats();unsigned long long start=now();
#ifdef BULK_BENCH_STEPS
 int rc=ftruncate(fd,2*B);if(!rc)rc=ftruncate(fd,3*B);if(!rc)rc=ftruncate(fd,4*B);if(!rc)rc=ftruncate(fd,TARGET);
#elif defined(BULK_BENCH_WRITE)
 int rc=pwrite(fd,expected,TARGET,0)==TARGET?0:-1;
#else
 int rc=ftruncate(fd,TARGET);
#endif
 unsigned long long tr=now();if(!rc){rc=fsync(fd);}unsigned long long fs=now();if(!rc){rc=syncfs(fd);}unsigned long long end=now();struct io_stats io1=iostats();dump_profile_records();
 ck(!rc,"successful durable workload");printf("BULK_BENCH_NS=%llu\n" OP_FIELD "=%llu\nFSYNC_NS=%llu\nSYNCFS_NS=%llu\nREAD_IOS=%llu\nWRITE_IOS=%llu\nWRITE_SECTORS=%llu\nFLUSH_IOS=%llu\n",end-start,tr-start,fs-tr,end-fs,io1.r-io0.r,io1.w-io0.w,io1.sectors-io0.sectors,io1.flush-io0.flush);close(fd);unsigned long long blocks=verify(TARGET);printf("FINAL_ALLOCATED_SECTORS=%llu\n",blocks);
 ck(!statfs("/mnt",&st),"statfs after");printf("ALLOCATED_CLUSTER_DELTA=%lld\n",(long long)before-(long long)st.f_bfree);ck(!umount("/mnt"),"clean workload unmount");
#ifndef BULK_BENCH_NATIVE
 ck(blocks==12*8,"Rust exact allocated sectors");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock independent native remount");ck(verify(TARGET)==12*8,"native exact physical allocation");ck(!umount("/mnt"),"native unmount");
#endif
 stop(1);
}
