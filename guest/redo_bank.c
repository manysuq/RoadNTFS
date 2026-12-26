/* SPDX-License-Identifier: GPL-2.0-only */
/* Experimental two-bank selector private QEMU guest PID1 only. */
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
#define SIZE (32*B)
#define PATH "/mnt/frag-write.bin"
#define BANK ",experimental_redo_epoch,experimental_redo_packed,experimental_redo_bank,experimental_redo_commit_fence,experimental_redo_batch_payload"
#define INIT "experimental_redo_async_init" BANK
#define LIVE "experimental_redo_async" BANK
#define OLD_OPTS ",experimental_redo_epoch,experimental_redo_packed,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_coalesce_checkpoint,experimental_redo_merge_checkpoint"
#define OLD_PACK "experimental_redo_async" OLD_OPTS
#define OLD_INIT "experimental_redo_async_init" OLD_OPTS
static unsigned char expected[SIZE],actual[SIZE],data[SIZE];
static void stop(int good){printf("REDO_BANK_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",what,errno);stop(0);}printf("PASS: %s\n",what);}
static void __attribute__((unused)) cut(void){for(;;){puts("REDO_BANK_CUT_READY");fflush(stdout);usleep(20000);}}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void old_bytes(void){for(size_t i=0;i<SIZE;i++)expected[i]=(17*i+9)%251+1;}
static void pattern(unsigned step){for(size_t i=0;i<SIZE;i++)data[i]=(i*17+(i>>7)+step*13)%251+1;}
static void want(unsigned step){pattern(step);memcpy(expected,data,SIZE);}
static void __attribute__((unused)) partial_want(void){memset(expected+B-7,0x5e,B+17);}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE,"fixed size exact");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected,SIZE),"full exact current data");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"independent reader");verify_fd(fd);close(fd);}
static void native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload guest private module");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after final recovery/drain");verify();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);}
static int __attribute__((unused)) open_writer(void){int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0&&(fcntl(fd,F_GETFL)&O_DSYNC),"actual O_DSYNC writer");return fd;}
static void __attribute__((unused)) full(int fd,unsigned step){pattern(step);ck(pwrite(fd,data,SIZE,0)==SIZE,"full 128KiB durable ACK");memcpy(expected,data,SIZE);verify_fd(fd);}
static void __attribute__((unused)) part(int fd){memset(data,0x5e,B+17);ck(pwrite(fd,data,B+17,B-7)==B+17,"partial three-block durable RMW ACK");partial_want();verify_fd(fd);}
static void __attribute__((unused)) terminal(int fd){errno=0;ck(pread(fd,actual,1,0)<0&&errno==EIO,"read latches EIO");errno=0;ck(pwrite(fd,data,SIZE,0)<0&&errno==EIO,"write latches EIO");errno=0;ck(fsync(fd)<0&&errno==EIO,"fsync latches EIO");errno=0;ck(syncfs(fd)<0&&errno==EIO,"syncfs latches EIO");}
static void __attribute__((unused)) tr(const char*p,const char*v){int fd=open(p,O_WRONLY);ck(fd>=0,"guest tracefs control open");ck(write(fd,v,strlen(v))==(ssize_t)strlen(v),"tracefs control");close(fd);}
static void __attribute__((unused)) trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL)||errno==EBUSY,"guest tracefs");tr("/trace/tracing_on","0");tr("/trace/events/block/block_rq_issue/enable","1");tr("/trace/events/block/block_rq_complete/enable","1");int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear trace");close(fd);tr("/trace/tracing_on","1");}
static void __attribute__((unused)) trace_end(const char*label){tr("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual block trace");printf("%s_BEGIN\n",label);char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,n,stdout);ck(n==0,"read complete trace");close(fd);printf("%s_END\n",label);}
static int __attribute__((unused)) kmsg(const char*needle){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"actual guest kmsg open");char b[4096];ssize_t n;int found=0;while((n=read(fd,b,sizeof(b)-1))>0){b[n]=0;if(strstr(b,needle)){printf("KMSG: %s\n",b);found++;}}close(fd);return found;}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/other",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");
 module("/rust_ntfs.ko");old_bytes();
#if defined(BANK_REJECT)
 ck(mount("/dev/vda","/mnt","rustntfs",0,LIVE)<0,"invalid bank recover mount refused");ck(mount("/dev/vda","/mnt","rustntfs",0,INIT)<0,"nonzero private anchor reinit refused");stop(1);
#elif defined(BANK_OLD_REJECT)
 ck(mount("/dev/vda","/mnt","rustntfs",0,OLD_PACK)<0,"old packed binary refuses nonzero bank format");ck(mount("/dev/vda","/mnt","rustntfs",0,OLD_INIT)<0,"old packed no incompatible reinit");stop(1);
#elif defined(BANK_OLD_PREP)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,OLD_INIT),"old packed control initializes zero anchor");
 verify();ck(!umount("/mnt"),"old clean private format");native();
#elif defined(BANK_NATIVE_REWRITE)
 want(2);ck(!syscall(SYS_delete_module,"rust_ntfs",0),"release private module before native write");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"native clean writable handoff");int fd=open_writer();verify_fd(fd);full(fd,3);ck(!fsync(fd)&&!close(fd)&&!umount("/mnt"),"native write and clean handoff");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);
#elif defined(BANK_INIT)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_bank")<0,"bare bank refused");ck(mount("/dev/vda","/mnt","rustntfs",0,OLD_PACK)<0,"old packed option refused");ck(mount("/dev/vda","/mnt","rustntfs",0,INIT ",experimental_group_commit")<0,"group conflict refused");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,INIT),"explicit zero-anchor bank init");
 ck(mount("/dev/vda","/other","rustntfs",0,OLD_PACK)<0,"mismatched format rejected");ck(!mount("/dev/vda","/other","rustntfs",0,LIVE),"exact matching reattach");ck(!umount("/other"),"second reference clean");ck(mount(NULL,"/mnt",NULL,MS_REMOUNT,LIVE)<0,"online policy change refused");
 int fd=open_writer();verify_fd(fd);errno=0;ck(pwrite(fd,data,17,7)<0&&errno==EOPNOTSUPP,"initial partial binding refused");ck(ftruncate(fd,SIZE+1)<0&&pwrite(fd,data,1,SIZE)<0,"resize/growth refused");ck(mmap(NULL,B,PROT_READ,MAP_PRIVATE,fd,0)==MAP_FAILED,"mmap refused");close(fd);ck(!umount("/mnt"),"clean init no write");native();
#elif defined(BANK_RECOVER_OLD)||defined(BANK_RECOVER_PRIOR)||defined(BANK_RECOVER_NEW)||defined(BANK_RECOVER_PARTIAL)||defined(BANK_RECOVER_STEP3)
#ifdef BANK_RECOVER_PRIOR
 want(1);
#elif defined(BANK_RECOVER_NEW)
 want(2);
#elif defined(BANK_RECOVER_PARTIAL)
 want(1);partial_want();
#elif defined(BANK_RECOVER_STEP3)
 want(3);
#endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"explicit bank replay mount");verify();ck(!umount("/mnt"),"clean replay drain");native();
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"existing bank anchor mount");int fd=open_writer();verify_fd(fd);
 trace_start();full(fd,1);ck(!fsync(fd)&&!syncfs(fd),"first durable fences");
#if defined(BANK_CLEAN)
 part(fd);int other=open("/mnt/second-write.bin",O_RDWR|O_DSYNC);ck(other>=0,"distinct equal-size owner");pattern(99);errno=0;ck(pwrite(other,data,SIZE,0)<0&&errno==EOPNOTSUPP,"disjoint owner rejected without latch");ck(!close(other),"other owner close");
 for(unsigned i=2;i<=40;i++)full(fd,i);part(fd);ck(!fsync(fd)&&!syncfs(fd),"final durable data fence");ck(!close(fd)&&!umount("/mnt"),"clean bank HOME handoff");trace_end("BANK_TRACE");ck(kmsg("RNTFS_REDO_BANK commits=42 payload_blocks=1344 clean=1")==1,"42 actual bank publications one HOME clean");native();
#elif defined(BANK_CUT)||defined(BANK_PARTIAL_CUT)
#ifdef BANK_PARTIAL_CUT
 part(fd);
#else
 full(fd,2);
#endif
 ck(!fsync(fd)&&!syncfs(fd),"second durable fences");trace_end("BANK_TRACE");cut();
#elif defined(BANK_PAYLOAD_FAIL)||defined(BANK_MARKER_FAIL)||defined(BANK_PREFLUSH_FAIL)||defined(BANK_POSTFLUSH_FAIL)||defined(BANK_WARM)
 pattern(2);errno=0;ck(pwrite(fd,data,SIZE,0)<0&&errno==EIO,"second transaction actual I/O EIO before ACK");terminal(fd);trace_end("BANK_TRACE");
#ifdef BANK_WARM
 ck(!close(fd)&&!umount("/mnt"),"same-device failed mount released");trace_start();ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"same-device warm selected guard then replay");trace_end("WARM_TRACE");want(2);verify();ck(!umount("/mnt"),"clean recovered handoff");native();
#else
 cut();
#endif
#elif defined(BANK_HOME_FAIL)||defined(BANK_CLEAN_MARKER_FAIL)||defined(BANK_CLEAN_FLUSH_FAIL)||defined(BANK_WARM_CLEAN)
 full(fd,2);ck(!fsync(fd)&&!syncfs(fd),"second durable fences before HOME");ck(!close(fd)&&!umount("/mnt"),"release mount after final drain attempt");ck(kmsg("redo unmount not clean")>0,"actual final drain error recorded");trace_end("BANK_TRACE");
#ifdef BANK_WARM_CLEAN
 trace_start();ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"warm selected clean guard");trace_end("WARM_TRACE");want(2);verify();fd=open_writer();full(fd,3);ck(!close(fd)&&!umount("/mnt"),"new post-guard bank clean handoff");native();
#else
 cut();
#endif
#endif
#endif
 stop(0);return 1;
}
