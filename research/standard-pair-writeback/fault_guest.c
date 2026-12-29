/* SPDX-License-Identifier: GPL-2.0-only
 * One rejected fsync and later write, on an enrolled disposable guest only.
 */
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
#include <time.h>
#include <unistd.h>
#define B 4096
#define OPT "standard_native_direct=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_grouped=1 standard_log_batch=1 standard_native_ordinary=1 ordinary_pair_writeback=1"
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static void module(const char*p,const char*opts){int fd=open(p,O_RDONLY);ck(fd>=0,p);ck(!syscall(SYS_finit_module,fd,opts,0),p);close(fd);}
static char msgs[1<<20];
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"DIRECT_WRITER_SUMMARY ","DIRECT_PAIR_SUMMARY ","DIRECT_BOUND_SUMMARY ","DIRECT_RAW_SUMMARY ","DIRECT_WAVE_SUMMARY ","DIRECT_COMPILED_SUMMARY ","DIRECT_UNCLEAN_SHUTDOWN=","STANDARD_SUMMARY ","I/O error","buffered DATA writeback failed"};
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
 module("/rust_ntfs.ko",access("/compiled",F_OK)==0?OPT " ordinary_bound_prepare=1 ordinary_raw_stamp=1 ordinary_meta_wave=1 ordinary_compiled_stamp=1":access("/wave",F_OK)==0?OPT " ordinary_bound_prepare=1 ordinary_raw_stamp=1 ordinary_meta_wave=1":access("/raw",F_OK)==0?OPT " ordinary_bound_prepare=1 ordinary_raw_stamp=1":access("/bound",F_OK)==0?OPT " ordinary_bound_prepare=1":OPT);
 struct timespec w={2000000000L,0};ck(!clock_settime(CLOCK_REALTIME,&w),"controlled baseline clock");
 const unsigned flags=MS_NOSUID|MS_NODEV|MS_NOATIME;
 ck(!mount("/dev/vda","/mnt","rntfsstdord",flags,"standard_native_ordinary"),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;
 unsigned char data[4*B];memset(data,0x9d,sizeof(data));
 ck(pwrite(f,data,sizeof(data),61*B)==(ssize_t)sizeof(data),"initial data dirty");
 ck(!fstat(f,&st)&&st.st_size==16777216,"live SI");
 unsigned long long m=((unsigned long long)st.st_mtim.tv_sec+11644473600ULL)*10000000ULL+st.st_mtim.tv_nsec/100;
 unsigned long long c=((unsigned long long)st.st_ctim.tv_sec+11644473600ULL)*10000000ULL+st.st_ctim.tv_nsec/100;
 errno=0;int x=fsync(f),e=errno;ck(x==-1&&e==EIO,"first fsync must fail");
 errno=0;int y=fsync(f),ey=errno;ck(y==-1&&ey==EIO,"latched fsync must fail");
 memset(data,0x4a,sizeof(data));
 errno=0;ssize_t z=pwrite(f,data,sizeof(data),161*B);int ez=errno;ck(z==-1&&ez==EIO,"subsequent write must fail");
 errno=0;int cl=close(f),ec=errno;ck(!umount("/mnt"),"unmount failed session");
 trace();
 errno=0;int re=mount("/dev/vda","/mnt","rntfsstdord",flags,"standard_native_ordinary"),er=errno;
 ck(re==-1,"dirty volume must refuse ordinary remount");
 printf("PAIR_FAULT_RESULT first_errno=%d second_errno=%d next_write_errno=%d close_rc=%d close_errno=%d reopen_errno=%d mtime=%llu ctime=%llu\n",e,ey,ez,cl,ec,er,m,c);
 stop(1);return 0;
}
