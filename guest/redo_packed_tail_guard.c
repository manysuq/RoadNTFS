/* SPDX-License-Identifier: GPL-2.0-only */
/* Retired-tail stabilization on non-init attach; private PID1 guest only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <linux/reboot.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define B 4096
#define SIZE (32*B)
#define LIVE "experimental_redo_async,experimental_redo_epoch,experimental_redo_coalesce_checkpoint,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_overlap_checkpoint,experimental_redo_merge_checkpoint,experimental_redo_packed"
static const char *path="/mnt/frag-write.bin";
static unsigned char expected[SIZE],actual[SIZE],data[B];
static void stop(int good){printf("TAIL_GUARD_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void baseline(void){for(size_t i=0;i<SIZE;i++)expected[i]=(unsigned char)((17*i+9)%251+1);}
static void __attribute__((unused)) pattern(int n){for(size_t i=0;i<B;i++)data[i]=(unsigned char)((37*i+19*n+51)%251+1);}
static void __attribute__((unused)) verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact size allocated");ck(pread(fd,actual,SIZE,0)==SIZE&&!memcmp(actual,expected,SIZE),"complete exact logical data");ck(pread(fd,actual,1,SIZE)==0,"EOF exact");}
static void __attribute__((unused)) verify_path(void){int fd=open(path,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static void __attribute__((unused)) native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload private writer");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after final drain");verify_path();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");}
static void __attribute__((unused)) cut(void){for(;;){puts("TAIL_GUARD_CUT_READY");fflush(stdout);usleep(10000);}}
static void trace_write(const char *path,const char *value){int fd=open(path,O_WRONLY);ck(fd>=0,"open guest tracefs control");ck(write(fd,value,strlen(value))==(ssize_t)strlen(value),"write guest tracefs control");close(fd);}
static void trace_start(void){mkdir("/trace",0700);ck(!mount("tracefs","/trace","tracefs",0,NULL)||errno==EBUSY,"guest-only tracefs");trace_write("/trace/tracing_on","0");trace_write("/trace/events/block/block_rq_issue/enable","1");trace_write("/trace/events/block/block_rq_complete/enable","1");int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0,"clear guest block trace");close(fd);trace_write("/trace/tracing_on","1");}
static void trace_end(const char*label){trace_write("/trace/tracing_on","0");int fd=open("/trace/trace",O_RDONLY);ck(fd>=0,"read actual guest block trace");printf("TAIL_%s_TRACE_BEGIN\n",label);char b[8192];ssize_t n;while((n=read(fd,b,sizeof(b)))>0)fwrite(b,1,(size_t)n,stdout);ck(n==0,"read complete trace");close(fd);printf("TAIL_%s_TRACE_END\n",label);ck(!umount("/trace"),"guest tracefs unmount");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"guest devtmpfs");module("/rust_ntfs.ko");baseline();
#ifdef TG_EMPTY_FAIL
 /* Existing audited synthetic 64MiB fixture with exact known /occupied.bin
  * sentinel. Identical direct write only to ensure QEMU backend flush cannot
  * coalesce an unchanged generation. No host device or mounted raw access. */
 unsigned char sentinel[B] __attribute__((aligned(B)));int raw=open("/dev/vda",O_RDWR|O_DIRECT);uint64_t size=0;struct stat st;
 ck(raw>=0&&!fstat(raw,&st)&&S_ISBLK(st.st_mode)&&!ioctl(raw,BLKGETSIZE64,&size)&&size==64ULL*1024*1024,"exact private guest 64MiB fixture");
 ck(pread(raw,sentinel,B,8768LL*B)==B,"read known sentinel block before mount");int exact=1;for(size_t i=0;i<B;i++)if(sentinel[i]!=0x4f)exact=0;ck(exact,"exact private sentinel payload");ck(pwrite(raw,sentinel,B,8768LL*B)==B,"identical sentinel write, no logical change");close(raw);
 trace_start();int r=mount("/dev/vda","/mnt","rustntfs",0,LIVE),e=errno;trace_end("EMPTY");ck(r<0&&e==EIO,"empty selected tail stabilization EIO refuses exposure");cut();
#elif defined(TG_EMPTY_RECOVER)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"empty recovery after guarded failure");verify_path();ck(!umount("/mnt"),"clean empty recovery unmount");native();stop(1);
#else
 ck(!mount("/dev/vda","/mnt","rustntfs",0,LIVE),"existing clean v3 anchor");int fd=open(path,O_RDWR|O_DSYNC);ck(fd>=0,"original O_DSYNC FD");verify_fd(fd);
 trace_start();pattern(0);ck(pwrite(fd,data,B,0)==B&&!fsync(fd)&&!syncfs(fd),"prior original write plus fences ACK");memcpy(expected,data,B);
 int failed=0;for(int i=0;i<200;i++){usleep(10000);if(fsync(fd)<0){failed=errno==EIO;break;}}ck(failed,"background retired-tail flush EIO after ACK");ck(syncfs(fd)<0&&errno==EIO,"mount fence latched");close(fd);trace_end("FAILED");
 ck(!umount("/mnt"),"unmount failed writer on same live device");
 trace_start();int r=mount("/dev/vda","/mnt","rustntfs",0,LIVE);trace_end("REOPEN");ck(!r,"warm remount succeeded without reboot");verify_path();
 fd=open(path,O_RDWR|O_DSYNC);ck(fd>=0,"open warm writer");for(int i=1;i<=8;i++){pattern(i);ck(pwrite(fd,data,B,i*B)==B&&!fsync(fd)&&!syncfs(fd),"warm original ACK and physical slot reuse");memcpy(expected+i*B,data,B);}verify_fd(fd);close(fd);ck(!umount("/mnt"),"clean warm final drain");native();stop(1);
#endif
}
