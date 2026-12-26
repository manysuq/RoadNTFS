/* SPDX-License-Identifier: GPL-2.0-only */
/* Private QEMU PID1 bounded wide pagecache writeback and cold copy proof. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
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
#define PART (32*B)
#define SIZE (128*PART)
#define PATH "/mnt/stream.bin"
#define PACK ",experimental_redo_epoch,experimental_redo_packed,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_packed_highwater"
#define BUF ",experimental_redo_buffered,experimental_redo_buffered_full_page"
#if defined(BW_WIDE)
#define CAP 128
#define POLICY ",experimental_redo_buffered_wide"
#define PREFIX_UNITS 2
#elif defined(BW_MAX)
#define CAP 256
#define POLICY ",experimental_redo_buffered_max"
#define PREFIX_UNITS 1
#else
#define CAP 32
#define POLICY ""
#define PREFIX_UNITS 1
#endif
#define UNIT (CAP*B)
#define PREFIX (UNIT*PREFIX_UNITS)
#define INIT "experimental_redo_async_init" PACK BUF POLICY
#define LIVE "experimental_redo_async" PACK BUF POLICY
#define STRICT "experimental_redo_async" PACK
static unsigned char expected[SIZE],actual[SIZE],data[PART];
static void stop(int good){printf("BUFFERED_WIDE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",what,errno);stop(0);}printf("PASS: %s\n",what);}
static void __attribute__((unused)) cut(void){for(;;){puts("BUFFERED_WIDE_CUT_READY");fflush(stdout);usleep(20000);}}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void baseline(void){for(size_t i=0;i<SIZE;i++)expected[i]=(17*i+9)%251+1;}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact allocated stream size");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected,SIZE),"complete exact logical stream");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open independent reader");verify_fd(fd);ck(!close(fd),"reader close");}
static void __attribute__((unused)) native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private module");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after final recovery/drain");verify();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);}
static int __attribute__((unused)) has_kmsg(const char*needle){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read actual guest kmsg");char b[4096];ssize_t n;int found=0;while((n=read(fd,b,sizeof(b)-1))>0){b[n]=0;if(strstr(b,needle))found=1;}close(fd);return found;}
static void __attribute__((unused)) wait_kmsg(const char*needle){for(int i=0;i<800;i++){if(has_kmsg(needle))return;usleep(10000);}ck(0,"expected actual test worker marker");}
static void __attribute__((unused)) stats(void){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"read buffered WB counters");char b[4096];ssize_t n;int found=0;while((n=read(fd,b,sizeof(b)-1))>0){b[n]=0;if(strstr(b,"RNTFS_BUFFERED calls=")){printf("KMSG: %s\n",b);found++;}}close(fd);ck(found==1,"one actual buffered summary");}
static void __attribute__((unused)) trace_write(const char*p,const char*v){int fd=open(p,O_WRONLY);ck(fd>=0,"open tracefs control");ck(write(fd,v,strlen(v))==(ssize_t)strlen(v),"write guest tracefs control");close(fd);}
static void __attribute__((unused)) trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL)||errno==EBUSY,"guest-only tracefs");trace_write("/trace/tracing_on","0");trace_write("/trace/events/block/block_rq_issue/enable","1");trace_write("/trace/events/block/block_rq_complete/enable","1");int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear guest block trace");close(fd);trace_write("/trace/tracing_on","1");}
static void __attribute__((unused)) trace_end(void){trace_write("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual guest trace");puts("WIDE_TRACE_BEGIN");char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,n,stdout);ck(n==0,"read complete trace");close(fd);puts("WIDE_TRACE_END");}
static int __attribute__((unused)) open_ordinary(void){int fd=open(PATH,O_RDWR);ck(fd>=0,"ordinary O_RDWR open");ck(!(fcntl(fd,F_GETFL)&(O_DSYNC|O_SYNC|O_DIRECT|O_APPEND)),"actual ordinary flags");struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE,"size without warming file");return fd;}
static unsigned char value(size_t at,unsigned step){return (37*at+(at>>7)+step*19+11)%251+1;}
static void __attribute__((unused)) expect_range(size_t at,size_t len,unsigned step){for(size_t j=0;j<len;j++)expected[at+j]=value(at+j,step);}
static void __attribute__((unused)) dirty_range(int fd,size_t at,size_t len,unsigned step){ck(!(at%PART)&&!(len%PART)&&at+len<=SIZE,"bounded exact user stream");for(size_t off=at;off<at+len;off+=PART){for(size_t j=0;j<PART;j++)data[j]=value(off+j,step);ck(pwrite(fd,data,PART,off)==PART,"ordinary 128KiB accepted");}expect_range(at,len,step);}
static void __attribute__((unused)) verify_range(int fd,size_t at,size_t len){for(size_t off=at;off<at+len;off+=PART){size_t n=at+len-off;if(n>PART)n=PART;ck(pread(fd,actual,n,off)==(ssize_t)n&&!memcmp(actual,expected+off,n),"exact written range visible");}}
static void __attribute__((unused)) terminal(int fd){errno=0;ck(pread(fd,actual,1,0)<0&&errno==EIO,"cached read now latches EIO");errno=0;ck(pwrite(fd,data,1,0)<0&&errno==EIO,"new ordinary write latches EIO");errno=0;ck(fsync(fd)<0&&errno==EIO,"later fsync latches EIO");errno=0;ck(syncfs(fd)<0&&errno==EIO,"syncfs latches EIO");}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");module("/rust_ntfs.ko");baseline();
#if defined(BW_RECOVER_UNIT)||defined(BW_RECOVER_PREFIX)||defined(BW_RECOVER_BOTH)||defined(BW_RECOVER_SHORT)
#ifdef BW_RECOVER_UNIT
 expect_range(0,UNIT,1);
#elif defined(BW_RECOVER_PREFIX)
 expect_range(0,PREFIX,1);
#elif defined(BW_RECOVER_BOTH)
 expect_range(0,PREFIX,1);expect_range(PREFIX,UNIT,2);
#else
 memset(expected,0x6a,B/2);memset(expected+2*B,0x7b,B);
#endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,STRICT),"existing strict packed reader recovery");verify();ck(!umount("/mnt"),"clean private recovery drain");native();
#elif defined(BW_OPTIONS)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init" PACK ",experimental_redo_buffered_wide")<0&&errno==EINVAL,"wide requires buffered");ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init" PACK ",experimental_redo_buffered_full_page")<0&&errno==EINVAL,"full-page requires buffered");ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_async_init" PACK BUF ",experimental_redo_buffered_wide,experimental_redo_buffered_max")<0&&errno==EINVAL,"wide/max conflict refused");ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit cold/wide policy init");ck(mount("/dev/vda","/mnt2","rustntfs",0,"experimental_redo_async" PACK ",experimental_redo_buffered")<0&&errno==EBUSY,"same SB policy mismatch refused");ck(!mount("/dev/vda","/mnt2","rustntfs",0,LIVE),"identical reattach");ck(!umount("/mnt2")&&!umount("/mnt"),"clean option seed");native();
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"existing clean anchor explicit buffered policy");int fd=open_ordinary();
#ifdef BW_SHORT_READ_FAIL
 trace_start();unsigned char *p=mmap(NULL,2*B,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);ck(p!=MAP_FAILED,"ordinary anonymous user pages");memset(p,0x6a,B);ck(!mprotect(p+B,B,PROT_NONE),"ordinary inaccessible source tail");errno=0;ssize_t n=pwrite(fd,p+B/2,B,0);int err=errno;printf("SHORT_READ_FAIL_RC=%zd errno=%d\n",n,err);ck(n<0&&err==EIO,"cold short-prefix suffix READ EIO before acceptance");ck(!munmap(p,2*B),"release user pages");verify_range(fd,0,B);ck(!fsync(fd),"no accepted dirty data after short-copy failure");trace_end();memset(data,0x7b,B);ck(pwrite(fd,data,B,2*B)==B,"subsequent full ordinary cold page accepted");memset(expected+2*B,0x7b,B);ck(!fsync(fd),"later durable page succeeds");ck(!close(fd)&&!umount("/mnt"),"native clean short-copy error drain");stats();native();
#elif defined(BW_SHORT)
 unsigned char *p=mmap(NULL,2*B,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);ck(p!=MAP_FAILED,"ordinary anonymous user pages");memset(p,0x6a,B);ck(!mprotect(p+B,B,PROT_NONE),"ordinary inaccessible source tail");errno=0;ssize_t n=pwrite(fd,p+B/2,B,0);int err=errno;printf("SHORT_COPY_RC=%zd errno=%d\n",n,err);ck(n==B/2||(n<0&&err==EFAULT),"actual partial acceptance or honest EFAULT");if(n>0)memset(expected,0x6a,n);ck(!munmap(p,2*B),"release user pages");verify_range(fd,0,B);memset(data,0x7b,B);ck(pwrite(fd,data,B,2*B)==B,"full cold overwrite accepted");memset(expected+2*B,0x7b,B);ck(!fsync(fd),"short/full page durable fence");ck(!close(fd)&&!umount("/mnt"),"native clean short-copy drain");stats();native();
#elif defined(BW_CLEAN)
 dirty_range(fd,0,UNIT,1);verify_range(fd,0,UNIT);ck(!fsync(fd),"actual durable max or wide unit");ck(!close(fd)&&!umount("/mnt"),"full clean native drain");stats();native();
#elif defined(BW_CUT)
 trace_start();dirty_range(fd,0,UNIT,1);ck(!fsync(fd),"one wide writeback epoch durable ACK");verify_range(fd,0,UNIT);trace_end();cut();
#else
 trace_start();dirty_range(fd,0,PREFIX,1);ck(!fsync(fd),"full pool prior durable ACK");verify_range(fd,0,PREFIX);puts("WIDE_PREFIX_FENCE_ACK");wait_kmsg("RNTFS_TEST_PACKED_BUFFERED_HOME_CAPTURE");dirty_range(fd,PREFIX,UNIT,2);
#ifdef BW_PRESSURE_FAIL
 errno=0;ck(fsync(fd)<0&&errno==EIO,"next actual fsync EIO wakes full-pool waiter");terminal(fd);
#else
 ck(!fsync(fd),"actual next fence after full pool retires");verify_range(fd,PREFIX,UNIT);
#endif
 ck(has_kmsg("RNTFS_TEST_PACKED_BUFFERED_RING_WAIT"),"actual full-pool writeback capacity wait");trace_end();cut();
#endif
#endif
 return 0;
}
