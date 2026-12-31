/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual full 4096-view checked batch with synthetic blkdebug error or
 * coherent raw-reader fallback. Never runs except isolated guest PID1. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/klog.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define B 4096
#define OPT "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1 standard_parallel_single_read=1 standard_mount_parallel=1 standard_upcase_wave=1 standard_initial_control_wave=1"
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static int flag(const char*p){return access(p,F_OK)==0;}
static char msgs[1<<20];
static unsigned char data[32*B],old[B],got[B];
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"MOUNT_INITIAL_CONTROL ","MOUNT_UPCASE_WAVE ","STANDARD_MOUNT_PARALLEL ","STANDARD_PARALLEL_READ ","STANDARD_WIDE_WINDOW ","STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","STANDARD_DIRECT_SUMMARY ","STANDARD_LARGE_FOLIO ","STANDARD_CONTROL ","STANDARD_VALIDATION ","STANDARD_WB ","I/O error","buffered DATA writeback failed"};
 for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){
  char *p=msgs;while((p=strstr(p,tags[k]))!=NULL){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);p=end+1;}
 }
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0,"module");
 ck(!syscall(SYS_finit_module,md,OPT,0),"load");close(md);
 ck(!mount("/dev/vda","/mnt","rntfsstdlab",MS_NOSUID|MS_NODEV|MS_NOATIME,"standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"),"mount");
 if(flag("/verify")){ck(!umount("/mnt"),"ordinary verify close");trace();puts("WIDE_REOPEN=PASS");stop(1);}
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==16777216,"target size");
 int qualified=flag("/qualified"),held=flag("/raw-open"),cached=flag("/raw-cache"),success=held||cached,raw=-1;
 unsigned long long native=0;
 if(qualified){memset(data,0x39,16*B);ck(pwrite(f,data,16*B,1200*B)==16*B,"prior owner");ck(!fsync(f),"first checked successful publication");puts("QUALIFIED_FIRST=PASS");}
 if(success){
  ck(!qualified,"coherence test has no prior writes");
  FILE *map=fopen("/physical","r");ck(map!=NULL&&fscanf(map,"%llu",&native)==1&&!fclose(map)&&native%B==0&&native+B<=128ull*1024*1024,"native target offset");
  int ex=open("/old-page",O_RDONLY);ck(ex>=0&&read(ex,old,B)==B&&!close(ex),"host old bytes");
  raw=open("/dev/vda",O_RDONLY);ck(raw>=0&&pread(raw,got,B,(off_t)native)==B&&!memcmp(got,old,B),"actual raw cache of old DATA");
  if(cached){ck(!close(raw),"drop opener retain cache");raw=-1;}
 }
 memset(data,0x7d,sizeof(data));
 for(unsigned i=0;i<128;i++)ck(pwrite(f,data,sizeof(data),(off_t)i*sizeof(data))==(ssize_t)sizeof(data),"ordinary same 128KiB pwrite");
 errno=0;int x=fsync(f),e=errno;
 if(success){
  ck(!x,"whole 4096-view checked fsync");
  if(raw<0)raw=open("/dev/vda",O_RDONLY);
  ck(raw>=0&&pread(raw,got,B,(off_t)native)==B&&!memcmp(got,data,B),"native raw cache exact new DATA");
  ck(!close(raw),"raw close");
  ck(pread(f,got,B,0)==B&&!memcmp(got,data,B),"file head exact");
  ck(pread(f,got,B,4095*B)==B&&!memcmp(got,data,B),"file tail exact");
  ck(!close(f)&&!umount("/mnt"),"normal close");
  trace();puts("WIDE_DATA_SUCCESS=PASS");stop(1);
 }
 ck(x==-1&&e==EIO,"actual wide fsync must fail");
 errno=0;int y=fsync(f),ey=errno;ck(y==-1&&ey==EIO,"latched fsync must fail");
 memset(data,0x4a,16*B);errno=0;ssize_t z=pwrite(f,data,16*B,900*B);int ez=errno;
 ck(z==-1&&ez==EIO,"latched write must fail");
 close(f);ck(!umount("/mnt"),"unmount failed session");
 trace();printf("WIDE_FAULT_RESULT first_errno=%d second_errno=%d next_write_errno=%d\n",e,ey,ez);stop(1);return 0;
}
