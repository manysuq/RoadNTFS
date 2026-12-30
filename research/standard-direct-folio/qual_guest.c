/* SPDX-License-Identifier: GPL-2.0-only */
/* All raw reads below are guests' own disposable whole vda, NEVER a host disk.
 * No raw write, no new mapping authority, no injected cache corruption. */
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
#define BASE "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_direct_folio=1"
#define OPT BASE " standard_normal_contract_fast=1 standard_cold_wave=1"
#define FAST "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static char msgs[1<<20];
static unsigned char data[B],got[B],old[B];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","STANDARD_DIRECT_SUMMARY "};
 for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){
  char *p=strstr(msgs,tags[k]);if(p){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);}
 }
}
static void check_refault(int f,off_t pos,const unsigned char *want){
 ck(!posix_fadvise(f,pos,B,POSIX_FADV_DONTNEED),"drop clean file page");
 ck(pread(f,got,B,pos)==B&&!memcmp(want,got,B),"file refault exact");
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int nofast=access("/nofast",F_OK)==0,nomodule=access("/nomodule",F_OK)==0,
     admission=access("/admission",F_OK)==0,
     held=access("/raw-open",F_OK)==0,cached=access("/raw-cache",F_OK)==0;
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0,"module");
 ck(!syscall(SYS_finit_module,md,nomodule?BASE:OPT,0),"load");close(md);
 if(admission||nofast||nomodule){
  errno=0;int x=mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,nofast?"standard_data_only":FAST),e=errno;
  ck((nofast||nomodule)?x==-1&&e==(nomodule?EOPNOTSUPP:EINVAL):x==0,"admission expected");
  if(x==0)ck(!umount("/mnt"),"ordinary admission close");
  trace();printf("DIRECT_ADMISSION rc=%d errno=%d\n",x,e);stop(1);return 0;
 }
 ck(!mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,FAST),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==16777216,"target size");
 /* A first clean full-page direct write followed by actual file refault. */
 memset(data,0x39,B);ck(pwrite(f,data,B,61*B)==B&&!fsync(f),"first checked full page");
 check_refault(f,61*B,data);
 if(!held&&!cached){
    /* Existing typed ordinary writer refuses unaligned offset/count.
     * Prove it does not dirty the page or latch a failure. Then explicitly
     * replace a full page with the same subrange changed, as before. */
    memcpy(old,data,B);memset(data+17,0x65,73);errno=0;
    ck(pwrite(f,data+17,73,61*B+17)==-1&&errno==EOPNOTSUPP,"partial write correctly refused");
    check_refault(f,61*B,old);
    ck(pwrite(f,data,B,61*B)==B&&!fsync(f),"full page replacement and checked fence");
    check_refault(f,61*B,data);
 } else {
    unsigned long long native;FILE *map=fopen("/physical","r");ck(map!=NULL,"native host oracle offset");
    ck(fscanf(map,"%llu",&native)==1&&native%B==0&&native+B<=128ull*1024*1024,"native host offset");fclose(map);
    int expected=open("/old-page",O_RDONLY);
    ck(expected>=0&&read(expected,old,B)==B&&!close(expected),"host old bytes");
    int raw=open("/dev/vda",O_RDONLY);ck(raw>=0,"raw readonly fixture");
    ck(pread(raw,got,B,(off_t)native)==B&&!memcmp(got,old,B),"preload existing old sector bytes");
    if(cached){ck(!close(raw),"close opener but retain bdev cache");raw=-1;}
    memset(data,0x81,B);ck(pwrite(f,data,B,320*B)==B&&!fsync(f),"coherent fallback with checked fence");
    if(raw<0)raw=open("/dev/vda",O_RDONLY);
    ck(raw>=0&&pread(raw,got,B,(off_t)native)==B&&!memcmp(got,data,B),"raw cache sees new exact bytes");
    ck(!close(raw),"raw close");
    check_refault(f,320*B,data);
 }
 ck(!close(f)&&!umount("/mnt"),"ordinary close");
 trace();puts("DIRECT_COHERENCE=PASS");stop(1);return 0;
}
