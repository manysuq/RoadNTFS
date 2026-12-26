/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual fixed-map redo async checkpoint correctness, guest PID 1 only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define BLK 4096
#define PATH "/mnt/large.bin"
#ifdef M5_BATCH
#define BATCH_OPTIONS ",experimental_redo_batch_payload"
#else
#define BATCH_OPTIONS ""
#endif
#ifdef M9_BORROW
#define BORROW_OPTIONS ",experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_borrow_input"
#else
#define BORROW_OPTIONS ""
#endif
#ifdef M10_FUA
#define FUA_OPTIONS ",experimental_redo_marker_fua"
#else
#define FUA_OPTIONS ""
#endif
#ifdef M11_LOG_BIO
#define BIO_OPTIONS ",experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_log_bio"
#else
#define BIO_OPTIONS ""
#endif
#if defined(M4_FENCE) && defined(M4_COALESCE)
#define ASYNC_OPTIONS "experimental_redo_async,experimental_redo_commit_fence,experimental_redo_coalesce_checkpoint" BATCH_OPTIONS BORROW_OPTIONS FUA_OPTIONS BIO_OPTIONS
#elif defined(M4_FENCE)
#define ASYNC_OPTIONS "experimental_redo_async,experimental_redo_commit_fence" BATCH_OPTIONS BORROW_OPTIONS FUA_OPTIONS BIO_OPTIONS
#else
#define ASYNC_OPTIONS "experimental_redo_async" BATCH_OPTIONS BORROW_OPTIONS FUA_OPTIONS BIO_OPTIONS
#endif
static unsigned char expected[255123],actual[255123],buf[3*BLK] __attribute__((unused));
static void stop(int good){printf("REDO_M3_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
#ifdef M10_TRACE_FAULT
static void trace_write(const char *path,const char *value){int fd=open(path,O_WRONLY);ck(fd>=0,"open guest tracefs control");ck(write(fd,value,strlen(value))==(ssize_t)strlen(value),"write guest tracefs control");close(fd);}
static void trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL),"guest-only tracefs");trace_write("/trace/tracing_on","0");
 trace_write("/trace/events/block/block_rq_issue/enable","1");trace_write("/trace/events/block/block_rq_complete/enable","1");
 int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear guest block trace");close(fd);trace_write("/trace/tracing_on","1");}
static void trace_end(void){trace_write("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual guest block trace");
 puts("M10_TRACE_BEGIN");char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,(size_t)n,stdout);ck(n==0,"read complete trace");close(fd);puts("M10_TRACE_END");}
#endif
#ifdef M10_FUA
static void queue_info(void){
 mkdir("/sys",0755);
 if(mount("sysfs","/sys","sysfs",MS_RDONLY,NULL)){puts("M10_QUEUE_CAPABILITY=unavailable");return;}
 const char *names[]={"write_cache","fua"};
 for(size_t i=0;i<2;i++){char path[128],value[128];snprintf(path,sizeof(path),"/sys/block/vda/queue/%s",names[i]);int fd=open(path,O_RDONLY);
  ssize_t n=fd<0?-1:read(fd,value,sizeof(value)-1);if(fd>=0)close(fd);
  if(n>0){value[n]=0;value[strcspn(value,"\n")]=0;printf("M10_QUEUE_%s=%s\n",names[i],value);}else printf("M10_QUEUE_%s=unavailable\n",names[i]);}
}
#endif
#ifdef M11_LOG_BIO
static int __attribute__((unused)) log_bio_kmsg(const char *needle){
 int kfd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(kfd>=0,"read actual direct log BIO kmsg");
 char line[2048];ssize_t a;int found=0;while((a=read(kfd,line,sizeof(line)-1))>0){line[a]=0;if(strstr(line,needle))found=1;}
 close(kfd);return found;
}
#endif
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void baseline(void){
 for(size_t i=0;i<sizeof(expected);i++)expected[i]=(i*37+(i>>9)+13)%251;
 for(size_t i=0;i<2*BLK;i++)expected[13+i]=(i*19+73)%251;
}
static void verify(void){
 int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");
 ck(pread(fd,actual,sizeof(actual),0)==sizeof(actual)&&!memcmp(actual,expected,sizeof(actual)),"entire ordinary payload correct");
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==sizeof(actual),"size preserved");
 ck(pread(fd,actual,BLK,sizeof(expected))==0,"EOF preserved");close(fd);
}
static void __attribute__((unused)) native(void){
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload guest rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent NTFS3 reopen");
 verify();ck(!umount("/mnt"),"native unmount");
}
static void mounted(const char*opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"mount explicit redo");}
static void __attribute__((unused)) cut(void){
#if defined(M10_FUA) || defined(M11_LOG_BIO)
 /* Kernel printk can split a serial userspace marker. Repeat only the
  * observation, without any further filesystem operation. */
 for(;;){puts("REDO_M3_POWER_CUT_READY");fflush(stdout);usleep(20000);}
#else
 puts("REDO_M3_POWER_CUT_READY");fflush(stdout);for(;;)pause();
#endif
}
static void __attribute__((unused)) patch(int fd,size_t off,size_t len,unsigned char v){
 memset(buf,v,len);ck(pwrite(fd,buf,len,off)==(ssize_t)len,"durable async redo write ACK");
 memset(expected+off,v,len);
 ck(pread(fd,actual,len,off)==(ssize_t)len&&!memcmp(actual,expected+off,len),"visible latest overlay bytes");
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/other",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 module("/rust_ntfs.ko");baseline();
#ifdef M10_FUA
 queue_info();
#endif
#ifdef M3_CLEAN
 mounted(ASYNC_OPTIONS);
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo")<0,"shared sync/async mode mismatch refused");
#ifdef M4_COALESCE
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo_async")<0,"shared checkpoint/fence mismatch refused");
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo_coalesce_checkpoint")<0,"standalone coalesce refused");
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo_commit_fence")<0,"standalone fence refused");
#endif
#ifdef M9_BORROW
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo_borrow_input")<0&&errno==EINVAL,"borrow requires async redo");
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo_async,experimental_redo_commit_fence,experimental_redo_coalesce_checkpoint,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint")<0&&errno==EBUSY,"same live SB may not switch borrow off");
#endif
#ifdef M10_FUA
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo_marker_fua")<0&&errno==EINVAL,"FUA marker requires async redo");
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo_async,experimental_redo_commit_fence,experimental_redo_coalesce_checkpoint,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_borrow_input")<0&&errno==EBUSY,"same live SB may not switch FUA marker off");
#endif
#ifdef M11_LOG_BIO
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo_log_bio")<0&&errno==EINVAL,"log BIO requires async batch redo");
 ck(mount("/dev/vda","/other","rustntfs",0,"experimental_redo_async,experimental_redo_commit_fence,experimental_redo_coalesce_checkpoint,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint")<0&&errno==EBUSY,"same live SB may not switch log BIO off");
#endif
 ck(!mount("/dev/vda","/other","rustntfs",0,ASYNC_OPTIONS),"matching async shared reference");
 ck(!umount("/other"),"release second reference");
 verify();
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open data");
 if(!ioctl(fd,FIFREEZE,0)){ioctl(fd,FITHAW,0);ck(0,"async freeze should refuse");}
 ck(errno==EOPNOTSUPP,"async freeze refused");
 ck(mmap(NULL,BLK,PROT_READ,MAP_PRIVATE,fd,0)==MAP_FAILED,"mmap refused");
 int small=open("/mnt/hello.txt",O_RDONLY);ck(small>=0&&read(small,actual,128)>0,"resident read preserved");close(small);
 for(size_t i=0;i<24;i++){
   patch(fd,BLK-13+(i%4)*19,BLK+27,(unsigned char)(0x40+i));
 }
#ifdef M4_COALESCE
 static unsigned char burst[128*1024];
 for (unsigned i=0;i<16;i++){
   memset(burst,0x80+i,sizeof(burst));
   ck(pwrite(fd,burst,sizeof(burst),0)==sizeof(burst),"full repeated 128KiB ACK");
   ck(!fsync(fd)&&!syncfs(fd),"repeated durable fences");
   memset(expected,0x80+i,sizeof(burst));
 }
#endif
#if defined(M9_BORROW) || defined(M11_LOG_BIO)
 patch(fd,sizeof(expected)-17,17,0x55); /* final partial cluster raw slack */
#endif
 ck(!fsync(fd),"fsync durable WAL fence");ck(!syncfs(fd),"syncfs durable WAL fence");
 close(fd);verify();
 ck(!umount("/mnt"),"clean async unmount drains worker");
#ifdef M4_COALESCE
 int kfd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(kfd>=0,"read worker diagnostics");
 char line[2048];ssize_t a;unsigned long long skipped=0,full=0,partial=0,scratch=0,fua=0,spans=0,blocks=0,fallback=0,failed=0;int found=0,fua_found=0,bio_found=0;
 while((a=read(kfd,line,sizeof(line)-1))>0){line[a]=0;char *p=strstr(line,"RNTFS_REDO_CHECKPOINT skipped=");
   if(p)sscanf(p,"RNTFS_REDO_CHECKPOINT skipped=%llu",&skipped);
   p=strstr(line,"RNTFS_REDO_BORROW full=");if(p){ck(sscanf(p,"RNTFS_REDO_BORROW full=%llu partial=%llu scratch=%llu",&full,&partial,&scratch)==3,"actual borrowed writer workspace counters");found++;}p=strstr(line,"RNTFS_REDO_FUA_MARKERS count=");if(p){ck(sscanf(p,"RNTFS_REDO_FUA_MARKERS count=%llu",&fua)==1,"actual durable FUA marker counter");fua_found++;}p=strstr(line,"RNTFS_REDO_LOG_BIO spans=");if(p){ck(sscanf(p,"RNTFS_REDO_LOG_BIO spans=%llu blocks=%llu fallback=%llu failed=%llu",&spans,&blocks,&fallback,&failed)==4,"actual direct log BIO counters");bio_found++;}}
 close(kfd);printf("REDO_COALESCED_RECORDS=%llu\n",skipped);
#ifdef M9_BORROW
 ck(found==1&&full==16&&partial==25&&scratch==40,"actual aligned borrowed inputs, partial work and warmed scratch");
#else
 ck(found==0,"ordinary mode no borrowed writer summary");
#endif
 printf("BORROW_FULL=%llu\nBORROW_PARTIAL=%llu\nBORROW_SCRATCH=%llu\n",full,partial,scratch);
#ifdef M10_FUA
 ck(fua_found==1&&fua==41,"actual 41 durable marker BIO completions across ring wrap");
#else
 ck(fua_found==0,"ordinary mode no FUA marker summary");
#endif
 printf("FUA_MARKERS=%llu\n",fua);
#ifdef M11_LOG_BIO
 ck(bio_found==1&&spans+fallback==41&&spans>0&&failed==0,"actual complete log BIO spans + pre-IO fallback counts");
#else
 ck(bio_found==0,"ordinary mode no direct log BIO summary");
#endif
 printf("LOG_BIO_SPANS=%llu\nLOG_BIO_BLOCKS=%llu\nLOG_BIO_FALLBACK=%llu\nLOG_BIO_FAILED=%llu\n",spans,blocks,fallback,failed);
 ck(skipped>0,"actual whole superseded home records skipped");
#endif
 mounted("experimental_redo");verify();ck(!umount("/mnt"),"sync redo sees async clean image");
 native();stop(1);
#elif defined(M5_MAX_CUT) || defined(M5_PAYLOAD_FAIL) || defined(M10_MARKER_FAIL)
 mounted(ASYNC_OPTIONS);verify();
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open maximum payload target");
 static unsigned char large[128*1024];memset(large,0xd5,sizeof(large));
#if defined(M5_PAYLOAD_FAIL) || defined(M10_MARKER_FAIL)
#ifdef M10_MARKER_FAIL
#ifdef M10_TRACE_FAULT
 trace_start();ssize_t wr=pwrite(fd,large,sizeof(large),0);int err=errno;trace_end();errno=err;
#ifdef M11_LOG_BIO
 ck(wr<0&&err==EIO,"actual normal marker/barrier error before ACK");
#else
 ck(wr<0&&err==EIO,"actual FUA marker/barrier error before ACK");
#endif
#else
 ck(pwrite(fd,large,sizeof(large),0)<0&&errno==EIO,"actual FUA marker/barrier error before ACK");
#endif
#else
#if defined(M11_LOG_BIO) && defined(M10_TRACE_FAULT)
 trace_start();ssize_t wr=pwrite(fd,large,sizeof(large),0);int err=errno;trace_end();errno=err;
 ck(wr<0&&err==EIO,"actual direct descriptor/payload BIO error before marker");
#else
 ck(pwrite(fd,large,sizeof(large),0)<0&&errno==EIO,"actual merged descriptor/payload error before marker");
#endif
#endif
 ck(fsync(fd)<0&&errno==EIO,"fsync error latch");
 ck(pread(fd,actual,BLK,0)<0&&errno==EIO,"read refused after failed batch");
#ifdef M11_WARM_RETRY
 close(fd);ck(!umount("/mnt"),"unmount latched failed direct log payload");
 mounted(ASYNC_OPTIONS);verify();
 fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"warm remount old data and reuse same slot");
 ck(pwrite(fd,large,sizeof(large),0)==sizeof(large)&&!fsync(fd)&&!syncfs(fd),"warm reuse actual full durable write");
 ck(log_bio_kmsg("RNTFS_REDO_LOG_BIO_COMPLETED span=1 blocks=33"),"actual direct BIO success after failed slot reuse");
 ck(pread(fd,actual,BLK,0)==BLK&&!memcmp(actual,large,BLK),"warm retry visible exact");
#endif
#else
 ck(pwrite(fd,large,sizeof(large),0)==sizeof(large),"maximum 32 data blocks + descriptor durable ACK");
 ck(!fsync(fd)&&!syncfs(fd),"durable ACK fences");
#ifdef M11_LOG_BIO
 ck(log_bio_kmsg("RNTFS_REDO_LOG_BIO_COMPLETED span=1 blocks=33"),"actual maximum33-block direct log BIO");
#endif
 ck(pread(fd,actual,BLK,0)==BLK&&!memcmp(actual,large,BLK),"overlay read after maximum batch");
#endif
 cut();
#elif defined(M5_RECOVER_MAX)
 memset(expected,0xd5,128*1024);mounted("experimental_redo");verify();
 ck(!umount("/mnt"),"maximum batch clean recovery");native();stop(1);
#elif defined(M3_SUCCESS_CUT)
 mounted(ASYNC_OPTIONS);verify();
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open target");
 patch(fd,BLK-7,BLK+17,0xa1);patch(fd,BLK+3,19,0xb2);
 ck(pread(fd,actual,BLK+17,BLK-7)==BLK+17&&!memcmp(actual,expected+BLK-7,BLK+17),"overlapping partial RMW exact pre-checkpoint");
#ifdef M4_FENCE
 ck(!fsync(fd),"already durable ACK fsync fence");
 ck(!syncfs(fd),"already durable ACK syncfs fence");
#endif
 cut();
#elif defined(M3_WORKER_FAIL)
 mounted(ASYNC_OPTIONS);verify();
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open target");
 patch(fd,0,3*BLK,0xc3);
 int failed=0;
 for(unsigned i=0;i<300;i++){
   if(fsync(fd)<0){ck(errno==EIO,"worker failure surfaced by fsync");failed=1;break;}
   usleep(10000);
 }
 ck(failed,"actual checkpoint failure after ACK");
 ck(syncfs(fd)<0&&errno==EIO,"syncfs reports checkpoint failure");
 ck(pread(fd,actual,BLK,0)<0&&errno==EIO,"postfailure read refused");
 ck(pwrite(fd,buf,BLK,4*BLK)<0&&errno==EIO,"postfailure write refused");
 cut();
#elif defined(M3_RECOVER_SUCCESS) || defined(M3_RECOVER_WORKER)
#ifdef M3_RECOVER_SUCCESS
 memset(expected+BLK-7,0xa1,BLK+17);memset(expected+BLK+3,0xb2,19);
#else
 memset(expected,0xc3,3*BLK);
#endif
 // Sync M2 code path must recover same persistent format independently
 // of async in-memory cache. No dormant worker during mount recovery.
 mounted("experimental_redo");verify();ck(!umount("/mnt"),"recovered clean");
 native();stop(1);
#else
#error test mode required
#endif
}
