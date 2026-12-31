/* SPDX-License-Identifier: GPL-2.0-only */
/* Isolated synthetic PID1: mount-only positive and incompatible-flag cases. */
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
#define BASE "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1"
#define TAIL " standard_large_grouped_read=1 standard_large_single_read=2"
#define FAST "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static char msgs[1<<20];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static int flag(const char*p){return access(p,F_OK)==0;}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int serial=flag("/serial"),nomount=flag("/nomount"),nomodule=flag("/nomodule"),nodirect=flag("/nodirect"),small=flag("/small"),nogroup=flag("/nogroup"),single1=flag("/single1");
 char args[1024];int want=nomodule?EOPNOTSUPP:nomount||nodirect||small||nogroup||single1?EINVAL:0;
 ck(snprintf(args,sizeof(args),"%s standard_normal_contract_fast=%d standard_cold_wave=1 standard_direct_folio=%d standard_large_folio_pages=%d standard_large_grouped_read=%d standard_large_single_read=%d standard_parallel_single_read=%d",BASE,!nomodule,!nodirect,small?4:16,!nogroup,single1?1:2,!serial)>0,"args");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0,"module");ck(!syscall(SYS_finit_module,fd,args,0),"load");close(fd);
 errno=0;int x=mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,nomount?"standard_data_only":FAST),e=errno;
 printf("PARALLEL_ADMISSION rc=%d errno=%d expected=%d\n",x,e,want);
 ck(want?x==-1&&e==want:x==0,"mount expectation");
 if(!want)ck(!umount("/mnt"),"no-write close");
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_PARALLEL_READ ","STANDARD_FAST_SUMMARY ","STANDARD_MOUNT ","STANDARD_VALIDATION "};
 for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){
  char *p=strstr(msgs,tags[i]);if(p){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);}
 }
 stop(1);return 0;
}
