/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual bounded existing one-cluster resize, append and recovery in VM. */
#define _GNU_SOURCE
#ifdef RNTFS_BATCH_ALLOC_TEST
#define SMALL_JOURNAL_OPTIONS "experimental_journal,experimental_batch_alloc"
#else
#define SMALL_JOURNAL_OPTIONS "experimental_journal"
#endif
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define PATH "/mnt/sandbox/alloc.txt"
static unsigned char expected[4096],b[4096];static size_t size;
static void stop(int good){printf("GROW_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS),"explicit journal mount");}
static void baseline(void){memset(expected,0,sizeof(expected));memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);size=708;}
static void __attribute__((unused)) grown(void){baseline();memcpy(expected+900,"MORE",4);size=904;}
static void __attribute__((unused)) shrunk(void){baseline();memset(expected+300,0,sizeof(expected)-300);size=300;}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size&&st.st_blocks==8,"size exact and same one allocated cluster");
 ck(pread(fd,b,sizeof(b),0)==(ssize_t)size&&!memcmp(b,expected,size),"all byte contents including zero gap exact");ck(pread(fd,b,1,size)==0,"EOF exact");}
static void verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static void __attribute__((unused)) native(void){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");
 ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify();
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");}
#if defined(GROW_SUCCESS)
static pthread_barrier_t barrier;
struct app { const char *text; };
static void *appender(void *arg){struct app *a=arg;int fd=open(PATH,O_WRONLY|O_APPEND);
 ck(fd>=0,"concurrent O_APPEND open");int rc=pthread_barrier_wait(&barrier);ck(rc==0||rc==PTHREAD_BARRIER_SERIAL_THREAD,"append barrier");
 ck(write(fd,a->text,4)==4,"actual atomic O_APPEND write");ck(!fsync(fd),"append fsync");close(fd);return NULL;}
#endif
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(GROW_SUCCESS)
 baseline();mountjournal();int fd=open(PATH,O_RDWR);ck(fd>=0,"open converted file");verify_fd(fd);
 ck(!ftruncate(fd,300),"positive shrink retains full cluster");shrunk();verify_fd(fd);
 ck(!ftruncate(fd,900),"grow after shrink initializes zero bytes");size=900;verify_fd(fd);
 // Both descriptors have independent positions; append under inode lock.
 pthread_t a,bth;struct app one={"AAAA"},two={"BBBB"};ck(!pthread_barrier_init(&barrier,NULL,2),"append barrier init");
 ck(!pthread_create(&a,NULL,appender,&one)&&!pthread_create(&bth,NULL,appender,&two),"start concurrent appenders");
 ck(!pthread_join(a,NULL)&&!pthread_join(bth,NULL),"join appenders");pthread_barrier_destroy(&barrier);
 unsigned char order[8];ck(pread(fd,order,8,900)==8,"read appended suffix");
 ck(!memcmp(order,"AAAABBBB",8)||!memcmp(order,"BBBBAAAA",8),"both appenders occupy unique EOF ranges");
 memcpy(expected+900,order,8);size=908;verify_fd(fd);
 ck(pwrite(fd,"MORE",4,1000)==4,"extending pwrite into retained cluster");memcpy(expected+1000,"MORE",4);size=1004;verify_fd(fd);
 ck(!ftruncate(fd,4096),"positive growth to cluster limit");size=4096;verify_fd(fd);
 ck(pwrite(fd,"END!",4,4092)==4,"overwriting end of full cluster");memcpy(expected+4092,"END!",4);verify_fd(fd);
 ck(ftruncate(fd,8193)<0,"beyond two-cluster ceiling refused");
 int ap=open(PATH,O_WRONLY|O_APPEND);ck(ap>=0,"open full append");unsigned char oversize[4097]={0};ck(write(ap,oversize,sizeof(oversize))<0,"append beyond two-cluster ceiling refused");close(ap);
 verify_fd(fd);ck(!fsync(fd),"final fsync");close(fd);ck(!umount("/mnt"),"resize clean unmount");
 mountjournal();verify();ck(!umount("/mnt"),"Rust reopen");native();stop(1);
#elif defined(GROW_FAIL) || defined(GROW_SHRINK_FAIL)
 baseline();mountjournal();verify();int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open grow transaction");
#ifdef GROW_SHRINK_FAIL
 ck(ftruncate(fd,300)<0&&errno==EIO,"injected shrinking transaction EIO");
#else
 ck(pwrite(fd,"MORE",4,900)<0&&errno==EIO,"injected growth transaction EIO");
#endif
 ck(fsync(fd)<0&&errno==EIO,"failure latch");ck(pwrite(fd,"X",1,0)<0&&errno==EIO,"subsequent write refused");ck(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"read refused pending recovery");cut();
#elif defined(GROW_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"interrupted rollback refuses mount");cut();
#elif defined(GROW_RECOVER_OLD) || defined(GROW_RECOVER_NEW) || defined(GROW_RECOVER_SHRUNK)
 baseline();
#ifdef GROW_RECOVER_NEW
 grown();
#elif defined(GROW_RECOVER_SHRUNK)
 shrunk();
#endif
 mountjournal();verify();ck(!umount("/mnt"),"recovery clean unmount");native();stop(1);
#elif defined(GROW_REFUSE)

 if(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0){
   ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corrupt metadata refused at stronger mount preflight");stop(1);
 }
 baseline();verify();int fd=open(PATH,O_RDWR);ck(fd>=0,"open corrupt ownership fixture");
 ck(pwrite(fd,"MORE",4,900)<0&&(errno==EUCLEAN||errno==EOPNOTSUPP),"unsafe one-cluster owner refused");
 verify_fd(fd);ck(!fsync(fd),"preflight refusal not poisoned");close(fd);ck(!umount("/mnt"),"refused clean unmount");stop(1);
#elif defined(GROW_RECOVERY_REFUSE)
 ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"dishonest checksum-valid log refused before replay");stop(1);
#else
#error test mode required
#endif
}
