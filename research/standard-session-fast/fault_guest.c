/* SPDX-License-Identifier: GPL-2.0-only
 * Ordinary EIO/latch test on the designated disposable fixed-DATA lab.
 * No crash, corruption, remount recovery or durable failed-epoch claim. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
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
#define OPT "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1"
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static char msgs[1<<20];
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_SUMMARY ","STANDARD_VALIDATION ","STANDARD_CONTROL ","STANDARD_FAST_SUMMARY ","I/O error","buffered DATA writeback failed"};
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
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==16777216,"target size");
 unsigned char data[4*B];int qualified=access("/qualified",F_OK)==0;
 if(qualified){memset(data,0x39,sizeof(data));ck(pwrite(f,data,sizeof(data),1200*B)==(ssize_t)sizeof(data),"initial member");ck(!fsync(f),"first checked successful publication");puts("QUALIFIED_FIRST=PASS");}
 if(access("/read-fault",F_OK)==0){
  ck(qualified,"qualified read fault");errno=0;ssize_t bad=pread(f,data,sizeof(data),1500*B);int er=errno;
  ck(bad==-1&&er==EIO,"read must fail");errno=0;int x=fsync(f),ef=errno;ck(x==-1&&ef==EIO,"latched fsync must fail");
  memset(data,0x4a,sizeof(data));errno=0;ssize_t z=pwrite(f,data,sizeof(data),900*B);int ez=errno;ck(z==-1&&ez==EIO,"latched write must fail");
  close(f);ck(!umount("/mnt"),"unmount failed session");trace();
  printf("READ_FAULT_RESULT read_errno=%d fsync_errno=%d next_write_errno=%d\n",er,ef,ez);stop(1);return 0;
 }
 memset(data,0x9d,sizeof(data));ck(pwrite(f,data,sizeof(data),61*B)==(ssize_t)sizeof(data),"member first");
 memset(data,0x6a,sizeof(data));ck(pwrite(f,data,sizeof(data),320*B)==(ssize_t)sizeof(data),"member second");
 errno=0;int x=fsync(f),e=errno;ck(x==-1&&e==EIO,"first fsync must fail");
 errno=0;int y=fsync(f),ey=errno;ck(y==-1&&ey==EIO,"latched fsync must fail");
 memset(data,0x4a,sizeof(data));errno=0;ssize_t z=pwrite(f,data,sizeof(data),900*B);int ez=errno;
 ck(z==-1&&ez==EIO,"latched write must fail");
 close(f);ck(!umount("/mnt"),"unmount failed session");
 trace();printf("GROUP_FAULT_RESULT first_errno=%d second_errno=%d next_write_errno=%d\n",e,ey,ez);
 stop(1);return 0;
}
