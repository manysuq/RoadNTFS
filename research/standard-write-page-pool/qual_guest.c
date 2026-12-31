/* SPDX-License-Identifier: GPL-2.0-only */
/* Only synthetic guest /dev/vda. Actual inaccessible user pages, ordinary
 * syscalls, warm cache hits and explicit task policy fallback. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/klog.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <linux/mempolicy.h>
#define B 4096
#define BASE "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1"
#define FAST BASE " standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1"
#define OPT FAST " standard_write_pool_pages=32"
#define MOUNT "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static char msgs[1<<20];
static unsigned char expected[32*B],got[32*B],buf[32*B];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","STANDARD_DIRECT_SUMMARY ","STANDARD_WRITE_POOL "};
 for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){
  char *p=strstr(msgs,tags[k]);if(p){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);}
 }
}
static void check_bytes(int f,size_t n,off_t pos){
 ck(pread(f,got,n,pos)==(ssize_t)n&&!memcmp(got,expected,n),"exact file bytes");
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int bad=access("/bad",F_OK)==0,probe=access("/badprobe",F_OK)==0,
     nodirect=access("/nodirect",F_OK)==0,nofast=access("/nofast",F_OK)==0,
     admission=access("/admission",F_OK)==0,shortcopy=access("/short",F_OK)==0,
     fault=access("/fault",F_OK)==0,warm=access("/warm",F_OK)==0,
     policy=access("/policy",F_OK)==0;
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 const char *opts=bad?FAST " standard_write_pool_pages=16":probe?FAST " standard_write_pool_probe=1":
     nodirect?BASE " standard_normal_contract_fast=1 standard_cold_wave=1 standard_write_pool_pages=32":OPT;
 int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0,"module");
 ck(!syscall(SYS_finit_module,md,opts,0),"load");close(md);
 if(bad||probe||nodirect||nofast||admission){
    errno=0;int x=mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,nofast?"standard_data_only":MOUNT),e=errno;
    ck(admission?x==0:x==-1&&e==EINVAL,"admission expected");
    if(!x)ck(!umount("/mnt"),"ordinary admission close");
    trace();printf("POOL_ADMISSION rc=%d errno=%d\n",x,e);stop(1);return 0;
 }
 ck(!mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,MOUNT),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;
 ck(!fstat(f,&st)&&st.st_size==16777216,"target size");
 int of=open("/expected",O_RDONLY);ck(of>=0&&read(of,expected,sizeof(expected))==(ssize_t)sizeof(expected)&&!close(of),"host old bytes");
 const off_t off=61*B;
 ssize_t n=0;
 int er=0,pol=0;
 if(shortcopy||fault){
    unsigned char *p=mmap(NULL,5*B,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    ck(p!=MAP_FAILED,"map test user bytes");memset(p,0x6a,5*B);
    if(fault)ck(!mprotect(p,5*B,PROT_NONE),"entire input inaccessible");
    else ck(!mprotect(p+3*B,2*B,PROT_NONE),"guard after two pages and 128B");
    errno=0;n=pwrite(f,p+B-128,4*B,off);er=errno;
    if(fault)ck(n==-1&&er==EFAULT,"actual EFAULT");
    else {
        ck(n>=2*B&&n<=2*B+128,"actual short user copy");
        memset(expected,0x6a,(size_t)n);
    }
    ck(!munmap(p,5*B),"unmap guard");
    check_bytes(f,4*B,off);
    ck(!fsync(f),"checked fence after fault or short copy");
    ck(!posix_fadvise(f,off,4*B,POSIX_FADV_DONTNEED),"drop verified file data");
    check_bytes(f,4*B,off);
 }else{
    if(policy){
        unsigned long nodes=1;errno=0;
        pol=(int)syscall(SYS_set_mempolicy,MPOL_BIND,&nodes,sizeof(nodes)*8);
        ck(pol==0,"explicit single-node task memory policy");
    }
    memset(buf,0x38,sizeof(buf));n=pwrite(f,buf,sizeof(buf),off);
    ck(n==(ssize_t)sizeof(buf)&&!fsync(f),"checked first 32 pages");
    if(warm){memset(buf,0x5d,sizeof(buf));ck(pwrite(f,buf,sizeof(buf),off)==(ssize_t)sizeof(buf)&&!fsync(f),"checked warm overwrite");}
    memcpy(expected,buf,sizeof(buf));check_bytes(f,sizeof(buf),off);
    ck(!posix_fadvise(f,off,sizeof(buf),POSIX_FADV_DONTNEED),"drop verified file data");check_bytes(f,sizeof(buf),off);
 }
 ck(!close(f)&&!umount("/mnt"),"ordinary close");trace();
 printf("POOL_QUAL_RESULT rc=%zd errno=%d policy_rc=%d\n",n,er,pol);stop(1);return 0;
}
