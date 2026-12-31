/* SPDX-License-Identifier: GPL-2.0-only
 * Guest PID 1 only: fixed synthetic ordinary synchronous direct g1. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/syscall.h>
#include <sys/klog.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/ioctl.h>
#include <linux/fs.h>
#include <unistd.h>
#include <time.h>
#define B 4096
#define FULL (16u*1024*1024)
#define TARGET "/mnt/stream.bin"
#define OPT "standard_data_only,standard_direct_g1_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static unsigned char data[33*B] __attribute__((aligned(B)));
static char msgs[1<<20];
struct io{unsigned long long rd,wr,fl;};
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));int n=klogctl(3,msgs,sizeof(msgs)-1);if(n>0){msgs[n]=0;char *p=msgs;while((p=strstr(p,"DIRECT_G1_"))){char*e=strchr(p,'\n');if(!e)break;printf("KLOG %.*s\n",(int)(e-p),p);p=e+1;}}stop(0);}}
static uint64_t ns(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC_RAW,&t),"clock");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static struct io used(void){
 FILE*f=fopen("/proc/diskstats","r");char l[512],nm[48];unsigned ma,mi;unsigned long long v[17];ck(f!=NULL,"diskstats");
 while(fgets(l,sizeof(l),f)){int n=sscanf(l,"%u %u %47s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",
 &ma,&mi,nm,v,v+1,v+2,v+3,v+4,v+5,v+6,v+7,v+8,v+9,v+10,v+11,v+12,v+13,v+14,v+15,v+16);
 if(n==20&&!strcmp(nm,"vda")){fclose(f);return(struct io){v[2],v[6],v[15]};}}
 fclose(f);ck(0,"no whole virtio stats");return(struct io){0};
}
static int flag(const char*p){return access(p,F_OK)==0;}
static void reject(ssize_t ret,int code,const char*label){if(ret!=-1||errno!=code)printf("rejection %s: actual=%lld errno=%d expected=%d\n",label,(long long)ret,errno,code);ck(ret==-1&&errno==code,label);}
static void deny_open(const char*path,int flags){int x=open(path,flags);ck(x<0,"unsupported open refused");}
static void check_nowrites(struct io before,const char*label){struct io a=used();ck(a.wr==before.wr&&a.fl==before.fl,label);}
static void good(int f,unsigned page,unsigned n,unsigned char fill,int pending_check){
 memset(data,fill,n*B);struct io a=used();uint64_t t=ns();ssize_t ret=pwrite(f,data,n*B,(off_t)page*B);uint64_t p=ns();int er=errno;
 printf("DIRECT_G1_ACCEPT page=%u pages=%u rc=%lld errno=%d pwrite_ns=%llu\n",page,n,(long long)ret,er,(unsigned long long)(p-t));if(ret!=(ssize_t)n*B){struct io q=used();printf("DIRECT_G1_FAILED_IO write_sectors=%llu flushes=%llu\n",q.wr-a.wr,q.fl-a.fl);errno=er;}ck(ret==(ssize_t)n*B,"exact direct pwrite");
 struct io b=used();ck(b.wr-a.wr==n*B/512&&b.fl==a.fl,"exact WRITE sectors before checked fence");
 if(pending_check){reject(pwrite(f,data,B,(off_t)3001*B),EBUSY,"one pending request");check_nowrites(b,"pending refusal");}
 t=ns();ck(!fsync(f),"checked fsync");uint64_t q=ns();struct io z=used();ck(z.wr==b.wr&&z.fl-b.fl==1,"one actual checked flush");
 printf("DIRECT_G1_CHECKED page=%u pages=%u fsync_ns=%llu write_sectors=%llu flushes=%llu\n",page,n,(unsigned long long)(q-t),b.wr-a.wr,z.fl-b.fl);
}
static void terminal(int f,int want_write){
 struct io a=used();memset(data,0x53,B);reject(pwrite(f,data,B,3333*B),want_write,"terminal next write");reject(fsync(f),EIO,"terminal fsync");check_nowrites(a,"terminal lower write/flush none");
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int goodmode=flag("/good"),write_fault=flag("/write-fault"),flush_fault=flag("/flush-fault"),partial=flag("/partial"),openers=flag("/openers"),poison=flag("/poison");
 int disabled=flag("/disabled"),physical_ro=flag("/physical-ro"),open_only=flag("/open-only");
 ck(goodmode+write_fault+flush_fault+partial+openers+poison+disabled+physical_ro+open_only==1,"one test mode");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int pf=open("/proc/sys/kernel/printk",O_WRONLY);ck(pf>=0&&write(pf,"3\n",2)==2&&!close(pf),"quiet");
 int fd=open("/dev/vda",O_RDONLY),ro=-1;ck(fd>=0&&!ioctl(fd,BLKROGET,&ro)&&ro==physical_ro&&!close(fd),"synthetic device mode");
 fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0,"module");
 char opts[512];int n=snprintf(opts,sizeof(opts),"standard_data_only=1 standard_direct_g1=%d joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_validation_shadow=1 standard_control_grouped=1 standard_control_shadow=1 standard_log_batch=1",!disabled);
 ck(n>0&&n<(int)sizeof(opts)&&!syscall(SYS_finit_module,fd,opts,0)&&!close(fd),"load distinct candidate");
 struct io boot=used();
 if(disabled||physical_ro){
  int x=mount("/dev/vda","/mnt","rntfsdirectg1",FLAGS,OPT);ck(x==-1,"unconfigured or physical readonly mount denied");
  check_nowrites(boot,"denied mount no writes");puts("DIRECT_G1_DENIED=PASS");stop(1);
 }
 if(open_only){
  reject(mount("/dev/vda","/mnt","rntfsdirectg1",FLAGS,"standard_data_only"),EOPNOTSUPP,"missing explicit condition opt-in");
  reject(mount("/dev/vda","/mnt","rntfsdirectg1",FLAGS,"standard_direct_g1_no_raw_metadata_writers"),EROFS,"missing Standard opt-in");
  ck(mount("/dev/vda","/mnt","rntfsdirectg1",FLAGS,"standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers")==-1,"old normal fast denied");
  ck(mount("/dev/vda","/mnt","rntfsdirectg1",FLAGS,"standard_data_only,standard_strict_terminal_session")==-1,"strict denied");
  reject(mount("/dev/vda","/mnt","rntfsdirectg1",FLAGS|MS_RDONLY,OPT),EOPNOTSUPP,"RO mode denied");
  check_nowrites(boot,"all mount refusals no writes");
 }
 ck(!mount("/dev/vda","/mnt","rntfsdirectg1",FLAGS,OPT),"exact admitted synthetic mount");
 int f=open(TARGET,O_WRONLY|O_DIRECT);ck(f>=0,"target direct write-only open");struct stat st;ck(!fstat(f,&st)&&st.st_size==FULL,"exact size");
 check_nowrites(boot,"no write on admission");
 if(open_only){
  deny_open(TARGET,O_RDONLY);deny_open(TARGET,O_RDWR|O_DIRECT);deny_open(TARGET,O_WRONLY);deny_open(TARGET,O_WRONLY|O_DIRECT|O_DSYNC);deny_open(TARGET,O_WRONLY|O_DIRECT|O_APPEND);deny_open(TARGET,O_WRONLY|O_DIRECT|O_TRUNC);deny_open("/mnt/lab-reserved.bin",O_WRONLY|O_DIRECT);deny_open("/mnt/lab-reserved.bin",O_RDONLY);
  reject(pwrite(f,data,B,1),EINVAL,"unaligned offset");reject(pwrite(f,data+1,B,0),EINVAL,"unaligned source");reject(pwrite(f,data,B-1,0),EINVAL,"unaligned byte count");reject(pwrite(f,data,33*B,0),EINVAL,"oversized request");
  reject(pwrite(f,data,B,FULL),EOPNOTSUPP,"EOF");reject(pwrite(f,data,2*B,FULL-B),EOPNOTSUPP,"cross EOF");
  ck(!fcntl(f,F_SETFL,fcntl(f,F_GETFL)&~O_DIRECT),"clear direct");
  reject(pwrite(f,data,B,0),EOPNOTSUPP,"no buffered fallback");
  ck(!fcntl(f,F_SETFL,fcntl(f,F_GETFL)|O_DIRECT),"restore direct");
  ck(ftruncate(f,FULL-1)==-1&&fallocate(f,0,0,B)==-1,"no resize or allocation");
  ck(rename(TARGET,"/mnt/other")==-1&&unlink(TARGET)==-1,"no namespace changes");
  ck(posix_fadvise(f,0,B,POSIX_FADV_WILLNEED)==EOPNOTSUPP,"no target readahead");
  ck(mmap(NULL,B,PROT_WRITE,MAP_SHARED,f,0)==MAP_FAILED,"no writable mapping");
  ck(!fsync(f),"empty fence no ACK");check_nowrites(boot,"all negative preflights no writes/flush");
  puts("DIRECT_G1_NEGATIVES=PASS");
 }else if(goodmode){good(f,1200,1,0x39,1);good(f,64,32,0x9d,1);}
 else if(write_fault||flush_fault||poison){
  good(f,1200,1,0x39,1);memset(data,0x6a,B);
  struct io a=used();errno=0;ssize_t rc=pwrite(f,data,B,1500*B);int e=errno;struct io b=used();
  printf("DIRECT_G1_SECOND rc=%lld errno=%d sectors=%llu\n",(long long)rc,e,b.wr-a.wr);
  if(flush_fault){ck(rc==B&&b.wr-a.wr==B/512&&b.fl==a.fl,"second pwrite before EIO fence");reject(fsync(f),EIO,"actual failed flush");}
  else {ck(rc==-1&&e==(poison?EUCLEAN:EIO),"second write rejected");if(poison)check_nowrites(a,"poison zero submitted");reject(fsync(f),EIO,"no ack after rejected write");}
  terminal(f,EIO);
 }else if(partial){
  uint64_t po=0;int x=open("/partial-offset",O_RDONLY);ck(x>=0&&read(x,&po,sizeof(po))==sizeof(po)&&!close(x),"independent boundary");
  unsigned char*two=mmap(NULL,2*B,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);ck(two!=MAP_FAILED&&po%B==0&&po+2*B<=FULL,"boundary memory");
  memset(two,0x7b,2*B);ck(!mprotect(two+B,B,PROT_NONE),"later extent user fault");
  struct io a=used();reject(pwrite(f,two,2*B,po),EFAULT,"actual partial GUP write");struct io b=used();ck(b.wr-a.wr==B/512&&b.fl==a.fl,"exact first partial WRITE completed");
  ck(!munmap(two,2*B),"release buffer");printf("DIRECT_G1_PARTIAL offset=%llu sectors=%llu\n",(unsigned long long)po,b.wr-a.wr);terminal(f,EIO);
 }else if(openers){
  int dev=open("/dev/vda",O_RDONLY);ck(dev>=0,"extra raw read opener (never read or write)");
  struct io a=used();reject(pwrite(f,data,B,1500*B),EOPNOTSUPP,"extra opener preflight");check_nowrites(a,"extra raw opener zero writes");
  ck(!close(dev),"close extra");terminal(f,EIO);
 }
 ck(!close(f)&&!umount("/mnt"),"ordinary drain");
 struct io end=used();printf("DIRECT_G1_IO read_sectors=%llu write_sectors=%llu flushes=%llu\n",end.rd-boot.rd,end.wr-boot.wr,end.fl-boot.fl);
 int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"summary");msgs[nr]=0;
 const char*tags[]={"STANDARD_MOUNT ","DIRECT_G1_SUMMARY ","DIRECT_G1_BIO ","STANDARD_VALIDATION ","STANDARD_CONTROL ","DIRECT_G1_FAIL ","I/O error"};
 for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){char*p=strstr(msgs,tags[i]);if(p){char*e=strchr(p,'\n');ck(e!=NULL,"trace");printf("%.*s\n",(int)(e-p),p);}}
 stop(1);return 0;
}
