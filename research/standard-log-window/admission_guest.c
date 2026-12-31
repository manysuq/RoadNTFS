/* SPDX-License-Identifier: GPL-2.0-only */
/* Synthetic PID1 only: complete native empty-log mount admission. No DATA writes. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/klog.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/syscall.h>
#include <unistd.h>
#define BASE "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2"
#define OPT BASE " standard_log_batch=1"
#define WIDE OPT " standard_log_window_pages=128"
#define SHADOW WIDE " standard_grouped=1 standard_validation_shadow=1"
#define FAST "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static char msgs[1<<20];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static int flag(const char*p){return access(p,F_OK)==0;}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int bad=flag("/bad64"),nolog=flag("/nolog"),nofast=flag("/nofast"),poison=flag("/poison"),poison32=flag("/poison32"),fault=flag("/fault"),shadow=flag("/shadow"),base=flag("/base32");
 const char *args=bad?OPT " standard_log_window_pages=64":nolog?BASE " standard_log_window_pages=128":
  (shadow||poison)?SHADOW:(base||poison32)?OPT:WIDE;
 int want=bad||nolog||nofast?EINVAL:poison||poison32?EOPNOTSUPP:fault?EIO:0;
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0,"module");ck(!syscall(SYS_finit_module,fd,args,0),"load");close(fd);
 errno=0;int x=mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,nofast?"standard_data_only":FAST),e=errno;
 printf("LOG_ADMISSION rc=%d errno=%d expected=%d\n",x,e,want);
 ck(want?x==-1&&e==want:x==0,"mount expectation");
 if(!want)ck(!umount("/mnt"),"no-write close");
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_LOG_WINDOW ","STANDARD_FAST_SUMMARY ","STANDARD_MOUNT ","STANDARD_VALIDATION ","I/O error"};
 for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){
  char *p=strstr(msgs,tags[i]);if(p){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);}
 }
 stop(1);return 0;
}
