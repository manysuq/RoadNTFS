/* SPDX-License-Identifier: GPL-2.0-only */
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
#define BASE "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_control_grouped=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1 standard_parallel_single_read=1 standard_log_batch=1 standard_cold_wave=1"
#define FAST "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static char msgs[1<<20];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static int flag(const char*p){return access(p,F_OK)==0;}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int wave=flag("/wave"),shadow=flag("/shadow"),fast=!flag("/no-fast"),joined=flag("/joined"),upcase=flag("/upcase");
 int want=flag("/expected-eio")?EIO:flag("/expected-euclean")?EUCLEAN:flag("/expected-einval")?EINVAL:flag("/expected-eopnotsupp")?EOPNOTSUPP:0;
 char args[1024];int n=snprintf(args,sizeof(args),"%s standard_normal_contract_fast=%d standard_mount_parallel=%d standard_initial_control_wave=%d standard_initial_control_shadow=%d standard_upcase_wave=%d",BASE,fast,joined,wave,shadow,upcase);ck(n>0&&n<(int)sizeof(args),"args");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0,"module");ck(!syscall(SYS_finit_module,fd,args,0),"load");close(fd);
 errno=0;int x=mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,fast?FAST:"standard_data_only"),e=errno;
 printf("INITIAL_CONTROL_ADMISSION rc=%d errno=%d expected=%d\n",x,e,want);ck(want?x==-1&&e==want:x==0,"mount expectation");
 if(!want){fd=open("/mnt/stream.bin",O_RDONLY);ck(fd>=0,"native lookup");close(fd);ck(!umount("/mnt"),"no-write close");}
 n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"MOUNT_INITIAL_CONTROL ","MOUNT_UPCASE_WAVE ","STANDARD_MOUNT ","STANDARD_FAST_SUMMARY ","STANDARD_VALIDATION ","COLD_MFT_CAPTURE ","STANDARD_MOUNT_PARALLEL ","I/O error"};
 for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){char*p=strstr(msgs,tags[i]);if(p){char*end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);}}
 stop(1);return 0;
}
