/* SPDX-License-Identifier: GPL-2.0-only */
/* Synthetic PID1 only: actual bit31 and disjoint owner masks, short/EFAULT. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/klog.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define B 4096
#define BASE "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1"
#define OPT BASE " standard_direct_folio=1 standard_large_folio_pages=32 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1"
#define MOUNT "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static unsigned char expected[32*B],got[32*B],buf[32*B];
static char msgs[1<<20];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static int flag(const char*p){return access(p,F_OK)==0;}
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","STANDARD_DIRECT_SUMMARY ","STANDARD_LARGE_FOLIO ","STANDARD_LARGE_READ_WAVE ","STANDARD_WIDE_WINDOW "};
 for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){
  char *p=strstr(msgs,tags[k]);if(p){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);}
 }
}
static void check_bytes(int f,off_t pos){ck(pread(f,got,sizeof(got),pos)==(ssize_t)sizeof(got)&&!memcmp(got,expected,sizeof(got)),"exact entire owner bytes");}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int bad=flag("/bad64"),chunk=flag("/chunk32"),nofast=flag("/nofast"),nodirect=flag("/nodirect"),admission=flag("/admission"),verify=flag("/verify");
 const char *opts=bad?BASE " standard_direct_folio=1 standard_large_folio_pages=64 standard_large_grouped_read=1 standard_fixed_data_wide=1":chunk?OPT " standard_direct_owner_chunks=1":
  nodirect?BASE " standard_large_folio_pages=32 standard_large_grouped_read=1 standard_fixed_data_wide=1":OPT;
 int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0,"module");ck(!syscall(SYS_finit_module,md,opts,0),"load");close(md);
 if(bad||chunk||nofast||nodirect||admission||verify){
  errno=0;int x=mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,nofast?"standard_data_only":MOUNT),e=errno;
  ck((admission||verify)?x==0:(x==-1&&e==EINVAL),"expected admission result");
  if(!x)ck(!umount("/mnt"),"no-write close");
  trace();
  printf("ORDER5_ADMISSION rc=%d errno=%d\n",x,e);stop(1);return 0;
 }
 ck(!mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,MOUNT),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==16777216,"target size");
 int of=open("/expected",O_RDONLY);ck(of>=0&&read(of,expected,sizeof(expected))==(ssize_t)sizeof(expected)&&!close(of),"host old owner bytes");
 const off_t off=64*B;ssize_t n=0;int e=0;
 if(flag("/mask")){
  memset(buf,0x38,sizeof(buf));n=pwrite(f,buf,sizeof(buf),off);ck(n==(ssize_t)sizeof(buf)&&!fsync(f),"first whole order5 owner");
  memcpy(expected,buf,sizeof(buf));check_bytes(f,off);
  /* Original fixed DATA contract requires aligned logical requests.
   * Prove an unaligned request is still rejected before any dirtying. */
  memset(buf,0x61,B);errno=0;ck(pwrite(f,buf,17,off+31*B+123)==-1&&errno==EOPNOTSUPP,"unaligned request remains rejected");check_bytes(f,off);
  ck(pwrite(f,buf,B,off+31*B)==B&&!fsync(f),"bit31 checked single dirty block");memset(expected+31*B,0x61,B);check_bytes(f,off);
  memset(buf,0x72,B);ck(pwrite(f,buf,B,off)==B,"bit0 dirty");memset(expected,0x72,B);
  memset(buf,0x84,B);ck(pwrite(f,buf,B,off+31*B)==B,"bit31 dirty");memset(expected+31*B,0x84,B);
  ck(!fsync(f),"disjoint bit0/31 checked fence");
 }else{
  int low=flag("/shortlow"),last=flag("/shortlast"),fault=flag("/fault");ck(low+last+fault==1,"one short/fault case");
  unsigned char *p=mmap(NULL,33*B,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
  ck(p!=MAP_FAILED,"source mmap");memset(p,0x6a,33*B);
  if(fault)ck(!mprotect(p,33*B,PROT_NONE),"inaccessible entire source");
  else if(low)ck(!mprotect(p+31*B,2*B,PROT_NONE),"whole last page inaccessible");
  else ck(!mprotect(p+32*B,B,PROT_NONE),"last page suffix inaccessible");
  errno=0;n=pwrite(f,last?p+B-128:p,32*B,off);e=errno;
  if(fault)ck(n==-1&&e==EFAULT,"actual EFAULT");
  else{ck(n==31*B+(last?128:0),"actual short prefix");memset(expected,0x6a,(size_t)n);}
  ck(!munmap(p,33*B),"source unmap");check_bytes(f,off);ck(!fsync(f),"checked short or empty fence");
 }
 check_bytes(f,off);ck(!posix_fadvise(f,off,sizeof(got),POSIX_FADV_DONTNEED),"drop verified cached data");check_bytes(f,off);
 ck(!close(f)&&!umount("/mnt"),"ordinary close");trace();printf("ORDER5_MASK rc=%zd errno=%d\n",n,e);stop(1);return 0;
}
