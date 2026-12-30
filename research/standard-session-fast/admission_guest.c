/* SPDX-License-Identifier: GPL-2.0-only
 * Actual synthetic guest opt-in/reconfiguration denial. No data writes. */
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
#define OPT "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1"
#define NORMAL "standard_data_only"
#define FAST "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static char msgs[1<<20];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void deny(const char *mountpoint,unsigned long flags,const char *opts,int e,const char *tag){
 errno=0;int x=mount("/dev/vda",mountpoint,"rntfsstdlab",flags,opts);int got=errno;
 printf("ADMISSION_DENY %s rc=%d errno=%d expected=%d\n",tag,x,got,e);ck(x==-1&&got==e,tag);
}
static unsigned count(const char *t){unsigned n=0;for(char*p=msgs;(p=strstr(p,t));p+=strlen(t))++n;return n;}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int enabled=access("/enable-fast",F_OK)==0;
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0,"module");
 ck(!syscall(SYS_finit_module,md,enabled?OPT " standard_normal_contract_fast=1 standard_normal_contract_shadow=1":OPT,0),"load");close(md);
 deny("/mnt",FLAGS,NORMAL ",standard_strict_terminal_session",EOPNOTSUPP,"strict-denied");
 deny("/mnt",FLAGS,NORMAL ",standard_normal_contract_fast",EOPNOTSUPP,"fast-denied");
 deny("/mnt",FLAGS,FAST "=1",EINVAL,"malformed-flag");
 deny("/mnt",FLAGS|MS_RDONLY,NORMAL,EOPNOTSUPP,"readonly-standard-denied");
 deny("/mnt",FLAGS,FAST ",standard_strict_terminal_session",EOPNOTSUPP,"fast-strict-denied");
 if(!enabled)deny("/mnt",FLAGS,FAST,EOPNOTSUPP,"flag-alone-denied");
 ck(!mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,NORMAL),"ordinary baseline mount");
 deny("/mnt",FLAGS|MS_REMOUNT,NORMAL,EOPNOTSUPP,"remount-denied");
 if(enabled)deny("/mnt2",FLAGS,FAST,EBUSY,"shared-baseline-to-fast-denied");
 ck(!umount("/mnt"),"normal close");
 if(enabled){
  deny("/mnt",FLAGS,FAST ",standard_normal_contract_shadow_no_raw_writers",EINVAL,"mixed-modes-denied");
  ck(!mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,FAST),"dual opt-in mount");
  deny("/mnt2",FLAGS,NORMAL,EBUSY,"shared-fast-to-baseline-denied");
  deny("/mnt",FLAGS|MS_REMOUNT,FAST,EOPNOTSUPP,"fast-remount-denied");
  ck(!umount("/mnt"),"fast close");
 }
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 ck(count("STANDARD_SESSION_FAST ")== (unsigned)enabled,"only dual opt-in activated");
 ck(count("STANDARD_FAST_SUMMARY ")== (unsigned)enabled,"only dual opt-in summary");
 if(enabled){char*p=strstr(msgs,"STANDARD_FAST_SUMMARY ");char*end=strchr(p,'\n');ck(end!=NULL,"summary");printf("%.*s\n",(int)(end-p),p);}
 printf("ADMISSION_PASS enabled=%d\n",enabled);stop(1);return 0;
}
