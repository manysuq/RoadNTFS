/* SPDX-License-Identifier: GPL-2.0-only
 * Guest PID 1 on independent synthetic regular-file image only. Exact
 * ordinary direct writes, grouped checked fsync, no real device access. */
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
#include <pthread.h>
#include <unistd.h>
#define B 4096
#define FULL (16u*1024*1024)
#define TARGET "/mnt/stream.bin"
#define OPT "standard_data_only,standard_direct_group_no_raw_metadata_writers"
#define BOUND OPT ",standard_direct_group_bounded"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static unsigned char data[33*B] __attribute__((aligned(B)));
static unsigned char race_data[4][B] __attribute__((aligned(B)));
static char msgs[1<<20];
struct io{unsigned long long rd,wr,fl;};
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));int n=klogctl(3,msgs,sizeof(msgs)-1);if(n>0){msgs[n]=0;char*p=msgs;while((p=strstr(p,"DIRECT_"))){char*e=strchr(p,'\n');if(!e)break;printf("KLOG %.*s\n",(int)(e-p),p);p=e+1;}}stop(0);}}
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
static void accept(int f,unsigned page,unsigned n,unsigned char fill){
 memset(data,fill,n*B);struct io a=used();ssize_t ret=pwrite(f,data,n*B,(off_t)page*B);int e=errno;struct io b=used();
 if(ret!=(ssize_t)n*B)printf("DIRECT_GROUP_ACCEPT_FAIL page=%u pages=%u rc=%lld errno=%d sectors=%llu\n",page,n,(long long)ret,e,b.wr-a.wr);
 ck(ret==(ssize_t)n*B,"ordinary direct receipt");ck(b.wr-a.wr==n*B/512&&b.fl==a.fl,"exact WRITE and no early flush");
}
static void fence(int f,int implicit){
 struct io a=used();ck(!(implicit?syncfs(f):fsync(f)),"checked fence");struct io b=used();
 ck(b.wr==a.wr&&b.fl-a.fl==1,"one actual group flush");
}
static void terminal(int f){
 struct io a=used();memset(data,0x53,B);reject(pwrite(f,data,B,3333*B),EIO,"terminal next write");reject(fsync(f),EIO,"terminal fsync");check_nowrites(a,"terminal lower write/flush none");
}
struct racer{pthread_barrier_t *bar;int f;unsigned index;ssize_t ret;int err;};
static void *race_worker(void *arg){
 struct racer*r=arg;memset(race_data[r->index],0xc0+r->index,B);
 pthread_barrier_wait(r->bar);
 r->ret=pwrite(r->f,race_data[r->index],B,(off_t)(1600+r->index)*B);r->err=errno;return NULL;
}
static uint64_t value_from(const char*path){uint64_t q=0;int x=open(path,O_RDONLY);ck(x>=0&&read(x,&q,sizeof(q))==sizeof(q)&&!close(x),"independent fixture coordinate");return q;}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int bounded=flag("/bounded"),good=flag("/good"),cap=flag("/cap"),write_fault=flag("/write-fault"),flush_fault=flag("/flush-fault"),partial=flag("/partial"),openers=flag("/openers"),cache=flag("/cache"),poison=flag("/poison"),syncmode=flag("/syncfs"),closemode=flag("/close"),race=flag("/race");
 int disabled=flag("/disabled"),physical_ro=flag("/physical-ro"),open_only=flag("/open-only");
 ck(good+cap+write_fault+flush_fault+partial+openers+cache+poison+syncmode+closemode+race+disabled+physical_ro+open_only==1,"one mode");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int pf=open("/proc/sys/kernel/printk",O_WRONLY);ck(pf>=0&&write(pf,"3\n",2)==2&&!close(pf),"quiet");
 int fd=open("/dev/vda",O_RDONLY),ro=-1;ck(fd>=0&&!ioctl(fd,BLKROGET,&ro)&&ro==physical_ro&&!close(fd),"synthetic device mode");
 fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0,"module");
 char opts[512];int n=snprintf(opts,sizeof(opts),"standard_data_only=1 standard_direct_group=%d standard_direct_group_bounded=%d joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_validation_shadow=1 standard_control_grouped=1 standard_control_shadow=1 standard_log_batch=1",!disabled,bounded);
 ck(n>0&&n<(int)sizeof(opts)&&!syscall(SYS_finit_module,fd,opts,0)&&!close(fd),"load distinct group candidate");
 struct io boot=used();const char*modeopt=bounded?BOUND:OPT;
 if(disabled||physical_ro){
  ck(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,modeopt)==-1,"unconfigured or physical readonly mount denied");
  check_nowrites(boot,"denied mount no writes");puts("DIRECT_GROUP_DENIED=PASS");stop(1);
 }
 if(open_only){
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,"standard_data_only"),EOPNOTSUPP,"missing explicit group opt-in");
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,"standard_direct_group_no_raw_metadata_writers"),EROFS,"missing Standard opt-in");
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,bounded?OPT:BOUND),EOPNOTSUPP,"mismatched bounded double opt-in");
  ck(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,"standard_data_only,standard_direct_g1_no_raw_metadata_writers")==-1,"g1 old mode refused");
  ck(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,"standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers")==-1,"old fast refused");
  ck(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,"standard_data_only,standard_strict_terminal_session")==-1,"strict refused");
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS|MS_RDONLY,modeopt),EOPNOTSUPP,"RO mode denied");
  check_nowrites(boot,"all mount refusals no writes");
 }
 ck(!mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,modeopt),"exact admitted synthetic group mount");
 int f=open(TARGET,O_WRONLY|O_DIRECT);ck(f>=0,"target direct write-only");struct stat st;ck(!fstat(f,&st)&&st.st_size==FULL,"exact size");
 check_nowrites(boot,"no writes at admission");
 if(open_only){
  deny_open(TARGET,O_RDONLY);deny_open(TARGET,O_RDWR|O_DIRECT);deny_open(TARGET,O_WRONLY);deny_open(TARGET,O_WRONLY|O_DIRECT|O_DSYNC);deny_open(TARGET,O_WRONLY|O_DIRECT|O_APPEND);deny_open(TARGET,O_WRONLY|O_DIRECT|O_TRUNC);deny_open("/mnt/lab-reserved.bin",O_WRONLY|O_DIRECT);deny_open("/mnt/lab-reserved.bin",O_RDONLY);
  reject(pwrite(f,data,B,1),EINVAL,"unaligned offset");reject(pwrite(f,data+1,B,0),EINVAL,"unaligned source");reject(pwrite(f,data,B-1,0),EINVAL,"unaligned byte count");reject(pwrite(f,data,33*B,0),EINVAL,"oversized request");
  reject(pwrite(f,data,B,FULL),EOPNOTSUPP,"EOF");reject(pwrite(f,data,2*B,FULL-B),EOPNOTSUPP,"cross EOF");
  ck(!fcntl(f,F_SETFL,fcntl(f,F_GETFL)&~O_DIRECT),"clear direct");reject(pwrite(f,data,B,0),EOPNOTSUPP,"no buffered fallback");ck(!fcntl(f,F_SETFL,fcntl(f,F_GETFL)|O_DIRECT),"restore direct");
  ck(ftruncate(f,FULL-1)==-1&&fallocate(f,0,0,B)==-1,"no resize or allocation");
  ck(rename(TARGET,"/mnt/other")==-1&&unlink(TARGET)==-1,"no namespace changes");ck(posix_fadvise(f,0,B,POSIX_FADV_WILLNEED)==EOPNOTSUPP,"no target readahead");
  ck(mmap(NULL,B,PROT_WRITE,MAP_SHARED,f,0)==MAP_FAILED,"no writable mapping");ck(!fsync(f),"empty fence no ACK");check_nowrites(boot,"negative preflights no writes/flush");puts("DIRECT_GROUP_NEGATIVES=PASS");
 }else if(good){
  accept(f,1200,1,0x39);accept(f,64,32,0x9d);accept(f,1200,1,0x4a);fence(f,0);
  accept(f,1500,1,0x6a);accept(f,1510,1,0x66);fence(f,0);
 }else if(cap){
  for(unsigned i=0;i<128;i++)accept(f,1000+i,1,0x40+(i%32));
  struct io a=used();reject(pwrite(f,data,B,2000*B),EBUSY,"bounded pending request cap");check_nowrites(a,"cap no lower I/O");fence(f,0);
  accept(f,2000,1,0x89);fence(f,0);
 }else if(write_fault||flush_fault){
  accept(f,1200,1,0x39);fence(f,0);
  accept(f,64,1,0x9d);
  if(write_fault){
   accept(f,80,1,0xb1);memset(data,0x6a,B);
   reject(pwrite(f,data,B,1500*B),EIO,"actual WRITE EIO in open group");
  }else{
   accept(f,1500,1,0x6a);reject(fsync(f),EIO,"actual FLUSH EIO in open group");
  }
  terminal(f);
 }else if(partial){
  accept(f,1200,1,0x39);uint64_t po=value_from("/partial-offset");
  unsigned char*two=mmap(NULL,2*B,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);ck(two!=MAP_FAILED&&po%B==0&&po+2*B<=FULL,"boundary memory");
  memset(two,0x7b,2*B);ck(!mprotect(two+B,B,PROT_NONE),"later extent user fault");
  struct io a=used();reject(pwrite(f,two,2*B,po),EFAULT,"actual partial GUP write");struct io b=used();ck(b.wr-a.wr==B/512&&b.fl==a.fl,"exact first partial WRITE completed");
  ck(!munmap(two,2*B),"release buffer");printf("DIRECT_GROUP_PARTIAL offset=%llu sectors=%llu\n",(unsigned long long)po,b.wr-a.wr);terminal(f);
 }else if(openers||cache){
  accept(f,1200,1,0x39);accept(f,1500,1,0x6a);
  int dev=open("/dev/vda",O_RDONLY);ck(dev>=0,"extra raw read opener, never write");
  if(openers){
   struct io a=used();reject(pwrite(f,data,B,1510*B),EOPNOTSUPP,"extra opener preflight");check_nowrites(a,"raw read opener zero new writes");ck(!close(dev),"close extra");terminal(f);
  }else{
   uint64_t off=value_from("/cache-offset");ck(off%B==0&&off>0&&off+B<(128ULL<<20),"independent cache target");
   struct io a=used();ck(pread(dev,data,B,off)==B,"actual buffered raw read of SECOND touched page");struct io b=used();ck(b.rd>a.rd&&b.wr==a.wr&&b.fl==a.fl,"real raw read with no write");
   for(unsigned i=0;i<B;i++)ck(data[i]==0x6a,"raw reader sees last completed DATA");
   ck(!close(dev),"close raw read opener");a=used();reject(fsync(f),EOPNOTSUPP,"whole pending cache fence refused");check_nowrites(a,"no flush after cache refusal");terminal(f);
  }
 }else if(poison){
  accept(f,1200,1,0x39);memset(data,0x6a,B);struct io a=used();
  reject(pwrite(f,data,B,1500*B),EUCLEAN,"scratch live FILE identity mismatch");check_nowrites(a,"scratch zero lower submit");terminal(f);
 }else if(syncmode||closemode){
  accept(f,1200,1,0x39);accept(f,1500,1,0x6a);
  if(syncmode){fence(f,1);struct io a=used();ck(!fsync(f),"already checked");check_nowrites(a,"no extra fence");}
 }else if(race){
  pthread_t th[4];struct racer rs[4];pthread_barrier_t bar;ck(!pthread_barrier_init(&bar,NULL,4),"barrier");
  struct io a=used();
  for(unsigned i=0;i<4;i++){rs[i]=(struct racer){.bar=&bar,.f=f,.index=i};ck(!pthread_create(&th[i],NULL,race_worker,&rs[i]),"thread");}
  for(unsigned i=0;i<4;i++)ck(!pthread_join(th[i],NULL)&&rs[i].ret==B,"group race receipt");
  ck(!pthread_barrier_destroy(&bar),"barrier end");struct io b=used();ck(b.wr-a.wr==4*B/512&&b.fl==a.fl,"exact 4 raced writes no early flush");fence(f,0);
 }
 ck(!close(f)&&!umount("/mnt"),"ordinary drain");
 struct io end=used();printf("DIRECT_GROUP_IO read_sectors=%llu write_sectors=%llu flushes=%llu\n",end.rd-boot.rd,end.wr-boot.wr,end.fl-boot.fl);
 int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"summary");msgs[nr]=0;
 const char*tags[]={"STANDARD_MOUNT ","DIRECT_GROUP ","DIRECT_G1_SUMMARY ","DIRECT_G1_BIO ","DIRECT_G1_LIVE ","DIRECT_G1_FAIL ","I/O error"};
 for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){char*p=strstr(msgs,tags[i]);if(p){char*e=strchr(p,'\n');ck(e!=NULL,"trace");printf("%.*s\n",(int)(e-p),p);}}
 stop(1);return 0;
}
