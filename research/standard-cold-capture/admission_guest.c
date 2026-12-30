/* SPDX-License-Identifier: GPL-2.0-only
 * Synthetic read-only admission operation: no file writes or raw modifications.
 */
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
#define OPT "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1"
#define FAST "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static char msgs[1<<20];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int poison=access("/poison",F_OK)==0, shadow=access("/shadow",F_OK)==0,
     bad=access("/bad",F_OK)==0, wave=access("/wave",F_OK)==0,
     nofast=access("/nofast",F_OK)==0, fault=access("/readfault",F_OK)==0;
 const char *args=poison?OPT " standard_cold_wave=1 standard_cold_shadow=1 standard_cold_shadow_poison=1":
     shadow?OPT " standard_cold_wave=1 standard_cold_shadow=1":
     bad?OPT " standard_cold_shadow=1":
     (wave||fault||nofast)?OPT " standard_cold_wave=1":OPT;
 int want=poison?EUCLEAN:(bad||nofast)?EINVAL:fault?EIO:0;
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0,"module");
 ck(!syscall(SYS_finit_module,fd,args,0),"load");close(fd);
 errno=0;int x=mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,nofast?"standard_data_only":FAST);int got=errno;
 printf("COLD_ADMISSION rc=%d errno=%d expected=%d\n",x,got,want);
 ck(want?x==-1&&got==want:x==0,"mount result");
 if(!want)ck(!umount("/mnt"),"ordinary close");
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"COLD_MFT_CAPTURE ","STANDARD_FAST_SUMMARY ","COLD_MFT_SHADOW_MISMATCH ","COLD_MFT_CAPTURE_FAIL "};
 for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){
     char *p=strstr(msgs,tags[i]);if(p){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);}
 }
 stop(1);return 0;
}
