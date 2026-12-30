/* SPDX-License-Identifier: GPL-2.0-only */
/* Isolated regular-file synthetic guest only. Direct writer + read wave
 * on ordinary file I/O, no raw mutation, no overlapping-page atomicity
 * claim. Concurrent child reads disjoint native file range; parent
 * verifies refault of acknowledged written pages afterward. */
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
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#define B 4096
#define W (128*B)
#define N 4
#define CHILD_READS 16
#define BASE0 "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1"
#define BASE BASE0 " standard_read_wave=1"
#define OPT BASE " standard_normal_contract_fast=1 standard_cold_wave=1"
#define WOPT OPT " standard_read_window_pages=128"
#define FAST "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static unsigned char expected[W],data[W],got[W];
static char msgs[1<<20];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static uint64_t ns(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC_RAW,&t),"clock");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","STANDARD_READ_WAVE ","STANDARD_READ_WINDOW ","STANDARD_DIRECT_SUMMARY "};
 for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){
  char *p=strstr(msgs,tags[k]);if(p){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);}
 }
}
static off_t pos(unsigned i){return (off_t)(128+192*i)*B;}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int nofast=access("/nofast",F_OK)==0,nomodule=access("/nomodule",F_OK)==0,
     admission=access("/admission",F_OK)==0,concurrent=access("/concurrent",F_OK)==0,
     held=access("/raw-open-refault",F_OK)==0,cached=access("/raw-cache-refault",F_OK)==0;
 int admit32=access("/admit32",F_OK)==0,admit64=access("/admit64",F_OK)==0,
     bad0=access("/bad0",F_OK)==0,bad33=access("/bad33",F_OK)==0,
     bad256=access("/bad256",F_OK)==0,nowave=access("/nowave",F_OK)==0;
 int control=admission||nofast||nomodule||admit32||admit64||bad0||bad33||bad256||nowave;
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0,"module");
 const char *args=nomodule?BASE " standard_read_window_pages=128":
   admit32?OPT " standard_read_window_pages=32":admit64?OPT " standard_read_window_pages=64":
   bad0?OPT " standard_read_window_pages=0":bad33?OPT " standard_read_window_pages=33":
   bad256?OPT " standard_read_window_pages=256":
   nowave?BASE0 " standard_normal_contract_fast=1 standard_cold_wave=1 standard_read_window_pages=128":
   control?WOPT:WOPT " standard_direct_folio=1";
 ck(!syscall(SYS_finit_module,md,args,0),"load");close(md);
 if(control){
  errno=0;int x=mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,nofast?"standard_data_only":FAST),e=errno;
  ck((nofast||nomodule||bad0||bad33||bad256||nowave)?x==-1&&e==(nomodule?EOPNOTSUPP:EINVAL):x==0,"admission expected");
  if(x==0)ck(!umount("/mnt"),"ordinary admission close");
  trace();printf("READ_WINDOW_ADMISSION rc=%d errno=%d\n",x,e);stop(1);return 0;
 }
 ck(!mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,FAST),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==16777216,"target size");
 int go[2],result[2];pid_t child=-1;uint64_t begin,end;
 int raw=-1;unsigned long long physical=0;
 if(held||cached){
    FILE *map=fopen("/physical","r");ck(map!=NULL,"independent native host offset");
    ck(fscanf(map,"%llu",&physical)==1&&physical%B==0&&physical+B<=128ull*1024*1024,"native host offset");fclose(map);
    int e=open("/old-page",O_RDONLY);ck(e>=0&&read(e,expected,B)==B&&!close(e),"old raw page oracle");
    raw=open("/dev/vda",O_RDONLY);ck(raw>=0&&pread(raw,got,B,(off_t)physical)==B&&!memcmp(got,expected,B),"preload old raw cache");
    if(cached){ck(!close(raw),"drop extra opener retain raw cache");raw=-1;}
 }
 if(concurrent){
    int e=open("/child-expected",O_RDONLY);ck(e>=0&&read(e,expected,W)==W&&!close(e),"child exact oracle");
    ck(!pipe(go)&&!pipe(result),"pipes");
    child=fork();ck(child>=0,"fork");
    if(child==0){
        close(go[1]);close(result[0]);char msg;
        int r=open("/mnt/stream.bin",O_RDONLY);if(r<0||read(go[0],&msg,1)!=1)_exit(2);
        close(go[0]);uint64_t times[2];times[0]=ns();
        for(unsigned j=0;j<CHILD_READS;j++){
            if(posix_fadvise(r,3000*B,W,POSIX_FADV_DONTNEED)||
               pread(r,got,W,3000*B)!=W||memcmp(got,expected,W))_exit(3);
        }
        times[1]=ns();if(close(r)||write(result[1],times,sizeof(times))!=(ssize_t)sizeof(times))_exit(4);
        close(result[1]);_exit(0);
    }
    close(go[0]);close(result[1]);
 }
 begin=ns();
 if(concurrent){ck(write(go[1],"g",1)==1&&!close(go[1]),"child go");}
 for(unsigned i=0;i<N;i++){
    memset(data,0x21+i,W);ck(pwrite(f,data,W,pos(i))==W&&!fsync(f),"ordinary pwrite and checked fence");
    if(i==0&&(held||cached)){
        if(raw<0)raw=open("/dev/vda",O_RDONLY);
        ck(raw>=0&&pread(raw,got,B,(off_t)physical)==B&&!memcmp(got,data,B),"new raw cache bytes after checked coherent fallback");
        ck(!close(raw),"raw close");raw=-1;
    }
 }
 end=ns();
 if(concurrent){
    int status;uint64_t times[2];ck(waitpid(child,&status,0)==child&&WIFEXITED(status)&&WEXITSTATUS(status)==0,"child read exact");
    ck(read(result[0],times,sizeof(times))==(ssize_t)sizeof(times)&&!close(result[0]),"child times");
    ck(times[0]<end&&times[1]>begin,"overlapping app intervals");
    printf("READ_WINDOW_CONCURRENT writer_begin=%llu writer_end=%llu reader_begin=%llu reader_end=%llu read_calls=%u\n",
         (unsigned long long)begin,(unsigned long long)end,(unsigned long long)times[0],(unsigned long long)times[1],CHILD_READS);
 }
 for(unsigned i=0;i<N;i++){
    memset(data,0x21+i,W);
    ck(!posix_fadvise(f,pos(i),W,POSIX_FADV_DONTNEED),"drop previously acknowledged clean file pages");
    ck(pread(f,got,W,pos(i))==W&&!memcmp(got,data,W),"refault after checked direct write exact");
 }
 ck(!close(f)&&!umount("/mnt"),"ordinary close");
 trace();puts("READ_WINDOW_COHERENCE=PASS");stop(1);return 0;
}
