/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define B 4096
#define SIZE (32*B)
#define CALLS 80
#define BASE "experimental_redo_async_init,experimental_redo_commit_fence,experimental_redo_batch_payload"
#define LIVE_BASE "experimental_redo_async,experimental_redo_commit_fence,experimental_redo_batch_payload"
#if defined(M7_COALESCE) || defined(M8_MERGE)
#define COALESCE ",experimental_redo_coalesce_checkpoint"
#else
#define COALESCE ""
#endif
#ifdef M8_MERGE
#define MERGE ",experimental_redo_merge_checkpoint"
#else
#define MERGE ""
#endif
#define OPTIONS BASE COALESCE ",experimental_redo_overlap_checkpoint" MERGE
static const char *path="/mnt/frag-write.bin";
static unsigned char expected[SIZE],buf[SIZE],payload[SIZE];
static void stop(int good){printf("REDO_OVERLAP_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void __attribute__((unused)) cut(void){puts("REDO_OVERLAP_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void verify(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact logical/allocated size");ck(pread(fd,buf,SIZE,0)==SIZE&&!memcmp(buf,expected,SIZE),"complete exact logical overlay/native payload");ck(pread(fd,buf,1,SIZE)==0,"EOF exact");}
static void __attribute__((unused)) native(void){module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"independent native RO after redo drain");int fd=open(path,O_RDONLY);ck(fd>=0,"open native target");verify(fd);close(fd);ck(!umount("/mnt"),"native unmount");}
static void __attribute__((unused)) shape(int i,size_t *off,size_t *n){
#ifdef M8_MERGE
 switch((i-1)%8){
  case 0:*off=0;*n=16*B;break;
  case 1:*off=12*B;*n=16*B;break;
  case 2:*off=24*B;*n=8*B;break;
  case 3:*off=0;*n=B;break;
  default:*off=(size_t)(i%32)*B;*n=B;break;
 }
#else
 if ((i-1)%8<4) {
#ifdef M7_COALESCE
  *n=SIZE/4;*off=(size_t)((i-1)%4)*(*n);
#else
  *n=SIZE;*off=0;
#endif
 } else {*n=B;*off=(size_t)(i%32)*B;}
#endif
}
static void __attribute__((unused)) ack_write(int fd,int i){size_t off,n;shape(i,&off,&n);
 for(size_t j=0;j<n;j++)payload[j]=(unsigned char)((i*53+j*19+(j>>8)*7)%251+1);
 if(pwrite(fd,payload,n,off)!=(ssize_t)n||fsync(fd)||syncfs(fd)){fprintf(stderr,"FAIL: durable ordinary write %d errno=%d\n",i,errno);stop(0);}
 memcpy(expected+off,payload,n);
 if(pread(fd,buf,n,off)!=(ssize_t)n||memcmp(buf,payload,n)){fprintf(stderr,"FAIL: exact immediate overlay read %d\n",i);stop(0);}
}
static int __attribute__((unused)) find_kmsg(int fd,const char *pattern){char line[4096];ssize_t n;int found=0;
 while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;if(strstr(line,pattern))found=1;}
 ck(n<0&&(errno==EAGAIN||errno==EWOULDBLOCK),"read live checkpoint observation");return found;
}
static int __attribute__((unused)) first_overlap(int fd){return find_kmsg(fd,"RNTFS_REDO_OVERLAP_FIRST_ACK pending=");}
static int __attribute__((unused)) wait_capture(void){
 int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"test-only guest checkpoint marker fd");
 for(int i=0;i<200;i++){if(find_kmsg(fd,"RNTFS_REDO_TEST_SNAPSHOT_DELAY")){puts("M7_TEST_ONLY_PREFIX_CAPTURED");return fd;}usleep(1000);}
 ck(0,"test-only checkpoint capture marker required");return fd;
}
static void __attribute__((unused)) summary(void){int fd=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(fd>=0,"open actual guest kernel ring");char line[4096];ssize_t n;int found=0;
 unsigned long long appends=0,acks=0,prefixes=0,suffix=0,waits=0;
 unsigned long long omitted=0,batches=0;int merged=0;
 while((n=read(fd,line,sizeof(line)-1))>0){line[n]=0;char *p=strstr(line,"RNTFS_REDO_OVERLAP appends=");if(p){ck(sscanf(p,"RNTFS_REDO_OVERLAP appends=%llu home_acks=%llu prefixes=%llu suffix=%llu waits=%llu",&appends,&acks,&prefixes,&suffix,&waits)==5,"actual snapshot checkpoint counters");found++;}p=strstr(line,"RNTFS_REDO_MERGED omitted=");if(p){ck(sscanf(p,"RNTFS_REDO_MERGED omitted=%llu batches=%llu",&omitted,&batches)==2,"actual durable merged final-block counters");merged++;}}
 ck(n<0&&(errno==EAGAIN||errno==EWOULDBLOCK)&&found==1,"one actual snapshot summary");close(fd);
 ck(prefixes>0&&appends>=acks,"snapshot prefixes and observed append counters");
#if !defined(M7_COALESCE) && !defined(M8_MERGE)
 ck(acks>0&&suffix>0,"actual new ACK before snapshot home completion and retained suffix");
#endif
#ifdef M8_MERGE
 ck(merged==1&&omitted>0&&batches>0,"actual partial shadowing and merged completion batches after retirement");
#else
 ck(merged==0,"ordinary mode no merged summary");
#endif
 printf("MERGED_OMITTED=%llu\nMERGED_BATCHES=%llu\n",omitted,batches);
#ifdef M7_PRESSURE
 ck(waits>0,"actual bounded ring wait/wakeup under ordinary write pressure");
#endif
 printf("OVERLAP_APPENDS=%llu\nOVERLAP_HOME_ACKS=%llu\nOVERLAP_PREFIXES=%llu\nOVERLAP_SUFFIX=%llu\nOVERLAP_WAITS=%llu\n",appends,acks,prefixes,suffix,waits);
}
int main(void){setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#ifdef M7_RECOVER
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo"),"independent synchronous replay");
 int fd=open(path,O_RDONLY);ck(fd>=0&&pread(fd,expected,SIZE,0)==SIZE,"read complete recovered bytes");verify(fd);close(fd);ck(!umount("/mnt"),"recover clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native();stop(1);
#else
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_redo_init,experimental_redo_overlap_checkpoint")<0&&errno==EINVAL,"overlap requires async redo");
#ifdef M8_MERGE
 ck(mount("/dev/vda","/mnt","rustntfs",0,BASE COALESCE MERGE)<0&&errno==EINVAL,"merge requires overlap");
 ck(mount("/dev/vda","/mnt","rustntfs",0,BASE ",experimental_redo_overlap_checkpoint" MERGE)<0&&errno==EINVAL,"merge requires coalescing");
#endif
 ck(!mount("/dev/vda","/mnt","rustntfs",0,OPTIONS),"explicit overlapping immutable checkpoint mount");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,LIVE_BASE COALESCE)<0&&errno==EBUSY,"same live SB may not switch overlap off");
#ifdef M8_MERGE
 ck(mount("/dev/vda","/mnt2","rustntfs",0,LIVE_BASE COALESCE ",experimental_redo_overlap_checkpoint")<0&&errno==EBUSY,"same live SB may not switch merge off");
#endif
 for(size_t i=0;i<SIZE;i++)expected[i]=(unsigned char)((i*17+9)%251+1);
 int fd=open(path,O_RDWR|O_DSYNC);ck(fd>=0,"ordinary O_DSYNC target");
#if defined(M8_WORKER_FAIL)
 /* First three verified ordinary writes, then fourth full-block O_DSYNC
  * ACK. Only log writes precede merged home failure, no raw target read. */
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact target shape before merged fault");
 for(int i=1;i<=3;i++){ack_write(fd,i);printf("M7_ACK=%d\n",i);}
 size_t off,n;shape(4,&off,&n);for(size_t j=0;j<n;j++)payload[j]=(unsigned char)((4*53+j*19+(j>>8)*7)%251+1);
 ck(pwrite(fd,payload,n,off)==(ssize_t)n,"fourth actual O_DSYNC ACK before merged home failure");puts("M7_ACK=4");
 int failed=0;for(int i=0;i<100;i++){usleep(20000);if(fsync(fd)<0){failed=errno==EIO;break;}}
 ck(failed,"merged home WRITE failure surfaced by fsync");ck(syncfs(fd)<0&&errno==EIO,"syncfs latch");
 ck(pread(fd,buf,B,0)<0&&errno==EIO,"read latch");ck(pwrite(fd,payload,B,0)<0&&errno==EIO,"write latch");cut();
#elif defined(M8_CUT)
 verify(fd);
 for(int i=1;i<=4;i++){ack_write(fd,i);printf("M7_ACK=%d\n",i);}
 int kmsg=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(kmsg>=0,"observe actual merged durable prefix");int retired=0;
 for(int i=0;i<300;i++){if(find_kmsg(kmsg,"RNTFS_REDO_MERGED_FIRST_RETIRE")){retired=1;break;}usleep(1000);}
 close(kmsg);ck(retired,"actual merged prefix durable retirement observed");
 ack_write(fd,5);puts("M7_ACK=5");verify(fd);cut();
#elif defined(M7_PRESSURE_FAIL)
 /* No pre-read at selected later home-WRITE fault sector. Wait for the
  * distinct test build's capture marker, fill four still-free log slots,
  * then force actual waiter to observe worker EIO. */
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact target shape before pressure fault");
 for(int i=1;i<=4;i++){ack_write(fd,i);printf("M7_ACK=%d\n",i);}
 int kmsg=wait_capture();
 for(int i=5;i<=8;i++){ack_write(fd,i);printf("M7_ACK=%d\n",i);}
 ck(pwrite(fd,payload,SIZE,0)<0&&errno==EIO,"full-ring waiting caller wakes with worker EIO");
 ck(find_kmsg(kmsg,"RNTFS_REDO_TEST_RING_WAIT"),"actual full-ring waiter entered");close(kmsg);
 ck(fsync(fd)<0&&errno==EIO&&syncfs(fd)<0&&errno==EIO,"all durability fences latched");
 ck(pread(fd,buf,B,0)<0&&errno==EIO,"read latch");cut();
#elif defined(M7_WORKER_FAIL)
 /* Full aligned write intentionally avoids preliminary data read at
  * the selected later home-WRITE fault sector. Verify via overlay ACK. */
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==SIZE&&st.st_blocks==SIZE/512,"same exact target shape before fault");
 ack_write(fd,1);puts("M7_ACK=1");
 int failed=0;for(int i=0;i<100;i++){usleep(20000);if(fsync(fd)<0){failed=errno==EIO;break;}}
 ck(failed,"snapshot worker WRITE failure surfaced by fsync after ACK");
 ck(syncfs(fd)<0&&errno==EIO,"syncfs error latch");
 ck(pread(fd,buf,B,0)<0&&errno==EIO,"read latch");
 ck(pwrite(fd,payload,B,0)<0&&errno==EIO,"write latch");cut();
#elif defined(M7_CUT)
 verify(fd);
 int kmsg=open("/dev/kmsg",O_RDONLY|O_NONBLOCK);ck(kmsg>=0,"observe overlap ACK from kernel ring");
 for(int i=1;i<=CALLS;i++){ack_write(fd,i);printf("M7_ACK=%d\n",i);if(first_overlap(kmsg)){close(kmsg);verify(fd);puts("M7_ACTUAL_OVERLAP_BEFORE_CUT");cut();}}
 ck(0,"expected an actual overlapping home ACK in bounded ordinary burst");
#else
 verify(fd);
#ifdef M7_PRESSURE
 for(int i=1;i<=4;i++)ack_write(fd,i);
 int markerfd=wait_capture();close(markerfd);
 for(int i=5;i<=CALLS;i++)ack_write(fd,i);
#else
 for(int i=1;i<=CALLS;i++)ack_write(fd,i);
#endif
 puts("M7_80_DURABLE_ACKS_AND_OVERLAY");verify(fd);close(fd);ck(!umount("/mnt"),"full clean snapshot+suffix drain");summary();ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native();stop(1);
#endif
#endif
}
