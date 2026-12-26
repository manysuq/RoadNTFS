/* SPDX-License-Identifier: GPL-2.0-only */
/* Private QEMU PID1 pagecache durability and lifecycle proof. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define B 4096
#ifdef BF_EOF_CLEAN
#define SIZE 255123
#define PATH "/mnt/large.bin"
#else
#define SIZE (32*B)
#define PATH "/mnt/frag-write.bin"
#endif
#define PART (B+17)
#define PACK ",experimental_redo_epoch,experimental_redo_packed,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_packed_highwater"
#define INIT "experimental_redo_async_init" PACK ",experimental_redo_buffered"
#define LIVE "experimental_redo_async" PACK ",experimental_redo_buffered"
#define STRICT "experimental_redo_async" PACK
static unsigned char expected[SIZE],actual[SIZE],data[PART];
static void stop(int good){printf("PACKED_BUFFERED_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",what,errno);stop(0);}printf("PASS: %s\n",what);}
static void __attribute__((unused)) cut(void){for(;;){puts("PACKED_BUFFERED_CUT_READY");fflush(stdout);usleep(20000);}}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void baseline(void){for(size_t i=0;i<SIZE;i++){
#ifdef BF_EOF_CLEAN
 expected[i]=(i*37+(i>>9)+13)%251;
#else
 expected[i]=(17*i+9)%251+1;
#endif
}}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE,"size preserved");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected,SIZE),"complete exact visible payload");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open independent reader");verify_fd(fd);ck(!close(fd),"reader close");}
static void __attribute__((unused)) native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private module");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after final recovery/drain");verify();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);}
static void __attribute__((unused)) print_buffered_stats(void){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual buffered summary");char b[4096];ssize_t n;int found=0;while((n=read(fd,b,sizeof(b)-1))>0){b[n]=0;if(strstr(b,"RNTFS_BUFFERED calls=")){printf("KMSG: %s\n",b);found++;}}close(fd);ck(found==1,"one actual buffered summary");}
static int __attribute__((unused)) has_kmsg(const char*needle){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual guest kmsg");char b[4096];ssize_t n;int found=0;while((n=read(fd,b,sizeof(b)-1))>0){b[n]=0;if(strstr(b,needle))found=1;}close(fd);return found;}
static void __attribute__((unused)) wait_kmsg(const char*needle){for(int i=0;i<800;i++){if(has_kmsg(needle))return;usleep(10000);}ck(0,"expected actual test worker marker");}
static void __attribute__((unused)) trace_write(const char*p,const char*v){int fd=open(p,O_WRONLY);ck(fd>=0,"open tracefs control");ck(write(fd,v,strlen(v))==(ssize_t)strlen(v),"write guest tracefs control");close(fd);}
static void __attribute__((unused)) trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL)||errno==EBUSY,"guest-only tracefs");trace_write("/trace/tracing_on","0");trace_write("/trace/events/block/block_rq_issue/enable","1");trace_write("/trace/events/block/block_rq_complete/enable","1");int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear guest block trace");close(fd);trace_write("/trace/tracing_on","1");}
static void __attribute__((unused)) trace_end(const char*label){trace_write("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual guest trace");printf("%s_BEGIN\n",label);char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,n,stdout);ck(n==0,"read complete trace");close(fd);printf("%s_END\n",label);}
static int __attribute__((unused)) open_ordinary(void){int fd=open(PATH,O_RDWR);ck(fd>=0,"ordinary O_RDWR open");ck(!(fcntl(fd,F_GETFL)&(O_DSYNC|O_SYNC|O_DIRECT|O_APPEND)),"actual ordinary flags");return fd;}
static void __attribute__((unused)) patch(int fd,off_t off,size_t len,unsigned char v){ck(len<=sizeof(data),"bounded user patch");memset(data,v,len);ck(pwrite(fd,data,len,off)==(ssize_t)len,"ordinary acceptance");memset(expected+off,v,len);}
static void __attribute__((unused)) expect_partial(void){for(int i=0;i<8;i++){off_t off=i*(SIZE/8)+B-7;for(int j=0;j<PART;j++)expected[off+j]=(17*j+19*i+37)%251+1;}}
static void __attribute__((unused)) dirty_partial(int fd){for(int i=0;i<8;i++){off_t off=i*(SIZE/8)+B-7;for(int j=0;j<PART;j++)data[j]=(17*j+19*i+37)%251+1;ck(pwrite(fd,data,PART,off)==PART,"ordinary unaligned write accepted");}expect_partial();verify();}
static void __attribute__((unused)) expected_dsync(void){memset(expected+7,0x71,17);memset(expected+B-7,0xa1,PART);}
static void __attribute__((unused)) expected_redirty(void){memset(expected+17,0x41,19);memset(expected+23,0xb7,13);}
static void __attribute__((unused)) terminal(int fd){errno=0;ck(pread(fd,actual,1,0)<0&&errno==EIO,"cached read now latches EIO");errno=0;ck(pwrite(fd,data,1,0)<0&&errno==EIO,"new ordinary write latches EIO");errno=0;ck(fsync(fd)<0&&errno==EIO,"later fsync latches EIO");errno=0;ck(syncfs(fd)<0&&errno==EIO,"syncfs latches EIO");}
static int __attribute__((unused)) actual_sync_range_rc;
static void __attribute__((unused)) *background(void*arg){int fd=*(int*)arg;actual_sync_range_rc=sync_file_range(fd,0,SIZE,SYNC_FILE_RANGE_WRITE|SYNC_FILE_RANGE_WAIT_AFTER);return NULL;}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");module("/rust_ntfs.ko");baseline();
#if defined(BF_RECOVER_OLD)||defined(BF_RECOVER_PARTIAL)||defined(BF_RECOVER_DSYNC)||defined(BF_RECOVER_REDIRTY)
#ifdef BF_RECOVER_PARTIAL
 expect_partial();
#elif defined(BF_RECOVER_DSYNC)
 expected_dsync();
#elif defined(BF_RECOVER_REDIRTY)
 expected_redirty();
#endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,STRICT),"existing strict reader/writer replays same packed format");verify();ck(!umount("/mnt"),"clean private recovery drain");native();
#elif defined(BF_OPTIONS)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_buffered")<0,"bare buffered option refused");ck(mount("/dev/vda","/mnt","rustntfs",0,INIT ",experimental_group_commit")<0&&errno==EINVAL,"strict grouping conflict refused");ck(mount("/dev/vda","/mnt","rustntfs",0,INIT ",experimental_redo_packed_fuse")<0&&errno==EINVAL,"fusion conflict refused");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit buffered init");ck(mount("/dev/vda","/mnt2","rustntfs",0,STRICT)<0&&errno==EBUSY,"live policy mismatch refused");ck(!mount("/dev/vda","/mnt2","rustntfs",0,LIVE),"identical reattach");ck(!umount("/mnt2"),"second mount clean");ck(mount(NULL,"/mnt",NULL,MS_REMOUNT,LIVE)<0,"online policy change refused");
 int fd=open_ordinary();verify_fd(fd);ck(pwrite(fd,data,1,SIZE)<0,"growth refused");ck(ftruncate(fd,SIZE+1)<0,"truncate refused");void*map=mmap(NULL,B,PROT_READ,MAP_PRIVATE,fd,0);ck(map==MAP_FAILED,"mmap refused");int pfd[2];ck(!pipe(pfd),"pipe for unsupported splice");loff_t where=0;ck(splice(fd,&where,pfd[1],NULL,B,0)<0,"splice refused");close(pfd[0]);close(pfd[1]);int direct=open(PATH,O_RDWR|O_DIRECT);if(direct>=0){void*aligned=NULL;ck(!posix_memalign(&aligned,B,B),"aligned direct user buffer");memset(aligned,0x33,B);ck(pwrite(direct,aligned,B,0)<0,"direct write refused");free(aligned);close(direct);}else puts("PASS: direct open refused");int app=open(PATH,O_WRONLY|O_APPEND);ck(app>=0&&write(app,data,1)<0,"append refused");close(app);verify_fd(fd);ck(!close(fd)&&!umount("/mnt"),"clean option seed");native();
#elif defined(BF_EOF_CLEAN)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"buffered unaligned EOF init");int fd=open_ordinary();verify_fd(fd);patch(fd,SIZE-17,17,0x55);patch(fd,B-7,PART,0x91);verify_fd(fd);ck(!fsync(fd),"actual EOF and crossing writeback fence");ck(!close(fd)&&!umount("/mnt"),"native clean EOF drain");print_buffered_stats();native();
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"existing clean anchor buffered mount");int fd=open_ordinary();verify_fd(fd);
#if defined(BF_CLOSE_DRAIN)
 dirty_partial(fd);ck(!close(fd)&&!umount("/mnt"),"ordinary close and unmount drains dirty pagecache without explicit fsync");print_buffered_stats();native();
#elif defined(BF_VOLATILE_CUT)
 trace_start();dirty_partial(fd);trace_end("BUFFER_TRACE");puts("ORDINARY_VISIBLE_NO_FENCE");cut();
#elif defined(BF_DSYNC_CUT)
 trace_start();patch(fd,7,17,0x71);int syncfd=open(PATH,O_RDWR|O_DSYNC);ck(syncfd>=0&&(fcntl(syncfd,F_GETFL)&O_DSYNC),"actual O_DSYNC FD on buffered mount");patch(syncfd,B-7,PART,0xa1);verify();puts("BUFFERED_DSYNC_DURABLE_ACK");patch(fd,31*B+17,13,0xc3);verify();trace_end("BUFFER_TRACE");cut();
#elif defined(BF_REDIRTY_CUT)
 trace_start();patch(fd,17,19,0x41);pthread_t th;ck(!pthread_create(&th,NULL,background,&fd),"actual WB_SYNC_NONE request thread");wait_kmsg("RNTFS_TEST_PACKED_BUFFERED_CAPTURE");patch(fd,23,13,0xb7);ck(!pthread_join(th,NULL)&&!actual_sync_range_rc,"first background writeback completed");ck(has_kmsg("RNTFS_TEST_PACKED_BUFFERED_WAIT"),"overlapping ordinary writer actually waited for prior folio WB");verify();ck(!fsync(fd),"redirtied latest bytes durable");trace_end("BUFFER_TRACE");cut();
#else
 trace_start();dirty_partial(fd);
#if defined(BF_FENCE_FAIL)||defined(BF_WARM)
 errno=0;ck(fsync(fd)<0&&errno==EIO,"ordinary accepted first, actual final fsync EIO");terminal(fd);trace_end("BUFFER_TRACE");
#ifdef BF_WARM
 ck(!close(fd)&&!umount("/mnt"),"terminal unmount retains private log");trace_start();ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"same-device warm selected log stabilized and replayed");trace_end("WARM_TRACE");verify();ck(!umount("/mnt"),"clean recovered native drain");native();
#else
 cut();
#endif
#else
#ifdef BF_SYNCFS_CUT
 ck(!syncfs(fd),"actual syncfs commits dirty pagecache units");
#else
 int fence=open(PATH,O_RDWR);ck(fence>=0,"second FD explicit fence");ck(!fsync(fence),"actual fsync from different open commits accepted bytes");ck(!close(fence),"fence FD close");
#endif
 puts("BUFFERED_FINAL_FENCE_ACK");verify();
#if defined(BF_WORKER_FAIL)||defined(BF_TAIL_FAIL)
 for(int i=0;i<1200;i++){if(fsync(fd)<0){ck(errno==EIO,"actual post-ACK checkpoint EIO");break;}usleep(10000);if(i==1199)ck(0,"checkpoint EIO not observed");}
 terminal(fd);
#endif
 trace_end("BUFFER_TRACE");cut();
#endif
#endif
#endif
 return 0;
}
