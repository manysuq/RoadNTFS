/* SPDX-License-Identifier: GPL-2.0-only
 * Same 16MiB content/1MiB block order and exact byte fence grouping.
 * Two request widths, stock and qualified conditional NORMAL Road mode.
 * Appended to existing signed-lab range benchmark prefix. */
#include <sys/stat.h>
#include <sys/klog.h>
#define FULL (16u*1024u*1024u)
#define CHUNK (1024u*1024u)
#define NARROW (128u*1024u)
#define C_MAX (FULL/NARROW)
static unsigned char in[FULL] __attribute__((aligned(B)));
static uint64_t pw[C_MAX],sy[C_MAX];
static char msgs[1<<20];
static void expect_param(const char*param,int enabled){
 char path[128],x[8];int n=snprintf(path,sizeof(path),"/sys/module/rust_ntfs/parameters/%s",param);
 ck(n>0&&n<(int)sizeof(path),"param path");int fd=open(path,O_RDONLY);ck(fd>=0,"actual loaded module parameter");
 ssize_t a=read(fd,x,sizeof(x));ck(a==2&&x[0]==(enabled?'Y':'N')&&x[1]=='\n'&&!close(fd),"actual module parameter");
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int stock=access("/nls_utf8.ko",F_OK)==0,permuted=access("/permuted",F_OK)==0,wide=access("/wide",F_OK)==0,
     exact=access("/home-exact",F_OK)==0,whole=access("/group16m",F_OK)==0;
 unsigned width=wide?CHUNK:NARROW,calls=FULL/width,group_bytes=whole?FULL:4*CHUNK,step=group_bytes/width,groups=0;
 ck(calls%step==0&&calls<=C_MAX&&group_bytes%width==0,"equal byte fence cadence");
 for(unsigned i=0;i<FULL;i++)in[i]=(unsigned char)((i/B+1u)*57u+(i%B)*5u);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 if(stock){module("/nls_utf8.ko","");module("/ntfs3.ko","");}
 else{
  char opt[512];int n=snprintf(opt,sizeof(opt),"standard_data_only=1 standard_direct_group=1 standard_direct_group_bounded=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_validation_shadow=0 standard_control_grouped=1 standard_control_shadow=0 standard_log_batch=1 standard_direct_home_exact=%d standard_direct_home_shadow=0 standard_direct_wide=%d",exact,wide);
  ck(n>0&&n<(int)sizeof(opt),"module opts");module("/rust_ntfs.ko",opt);
  ck(!mkdir("/sys",0700)||errno==EEXIST,"sys dir");ck(!mount("sysfs","/sys","sysfs",MS_RDONLY,NULL),"actual loaded bools");
  expect_param("standard_direct_group",1);expect_param("standard_direct_group_bounded",1);expect_param("standard_direct_wide",wide);
  expect_param("standard_grouped",1);expect_param("standard_log_batch",1);expect_param("standard_control_grouped",1);
  expect_param("standard_validation_shadow",0);expect_param("standard_control_shadow",0);
  expect_param("standard_direct_home_exact",exact);expect_param("standard_direct_home_shadow",0);
  ck(!umount("/sys"),"sysfs unmount");
 }
 printf("DIRECT_GROUP_WIDE_BENCH_MODE stock=%d wide=%d exact=%d width=%u group_bytes=%u permuted=%d\n",stock,wide,exact,width,group_bytes,permuted);
 struct timespec w={2000000000L,0};ck(!clock_settime(CLOCK_REALTIME,&w),"controlled baseline clock");
 char mopt[256];int n=snprintf(mopt,sizeof(mopt),"standard_data_only,standard_direct_group_no_raw_metadata_writers,standard_direct_group_bounded%s%s",exact?",standard_direct_group_home_exact":"",wide?",standard_direct_group_wide":"");
 ck(n>0&&n<(int)sizeof(mopt),"mount opts");
 struct io boot=used();uint64_t mount_at=ns();
 ck(!mount("/dev/vda","/mnt",stock?"ntfs3":"rntfsdirectgrp",MS_NOSUID|MS_NODEV|MS_NOATIME,stock?"iocharset=utf8":mopt),"mount");
 int f=open("/mnt/stream.bin",O_WRONLY|O_DIRECT);ck(f>=0,"O_DIRECT target");struct stat st;ck(!fstat(f,&st)&&st.st_size==FULL&&(fcntl(f,F_GETFL)&O_DIRECT),"size and flag");
 struct io pre=used();uint64_t start=ns(),sum_pw=0,sum_fs=0;
 for(unsigned e=0;e<calls;e++){
  unsigned at=e*width,block=at/CHUNK,inside=at%CHUNK;
  if(permuted)block=(5u+7u*block)%16u;
  unsigned pos=block*CHUNK+inside;
  uint64_t a=ns();ck(pwrite(f,in+pos,width,pos)==width,"pwrite");uint64_t b=ns();sum_pw+=(pw[e]=b-a);
  if((e+1)%step==0){uint64_t t=ns();ck(!fsync(f),"fsync");sum_fs+=(sy[groups++]=ns()-t);}
 }
 uint64_t done=ns();struct io measured=used();ck(!fstat(f,&st)&&st.st_size==FULL&&groups==calls/step,"unchanged logical size/cadence");
 uint64_t mt=((uint64_t)st.st_mtim.tv_sec+11644473600ULL)*10000000ULL+st.st_mtim.tv_nsec/100,ct=((uint64_t)st.st_ctim.tv_sec+11644473600ULL)*10000000ULL+st.st_ctim.tv_nsec/100;
 uint64_t drain=ns();ck(!close(f)&&!umount("/mnt"),"ordinary drain");uint64_t end=ns();struct io z=used();
 printf("DIRECT_GROUP_BENCH calls=%u bytes=%u step=%u groups=%u mount_open_ns=%llu work_ns=%llu pwrite_ns=%llu fsync_ns=%llu drain_ns=%llu total_ns=%llu work_read_sectors=%llu work_write_sectors=%llu work_flush=%llu final_write_sectors=%llu final_flush=%llu mt=%llu ct=%llu\n",
 calls,calls*width,step,groups,(unsigned long long)(start-mount_at),(unsigned long long)(done-start),(unsigned long long)sum_pw,(unsigned long long)sum_fs,(unsigned long long)(end-drain),(unsigned long long)(end-mount_at),
 measured.rd-pre.rd,measured.wr-pre.wr,measured.fl-pre.fl,z.wr-boot.wr,z.fl-boot.fl,(unsigned long long)mt,(unsigned long long)ct);
 for(unsigned i=0;i<calls;i++)printf("DIRECT_GROUP_CALL %u %llu\n",i,(unsigned long long)pw[i]);
 for(unsigned i=0;i<groups;i++)printf("DIRECT_GROUP_FS %u %llu\n",i,(unsigned long long)sy[i]);
 if(!stock){
  int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"log");msgs[nr]=0;const char*tags[]={"DIRECT_G1_SUMMARY ","DIRECT_G1_BIO ","DIRECT_GROUP ","DIRECT_G1_LIVE ","DIRECT_GROUP_HOME ","DIRECT_GROUP_WIDE "};
  for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){char*p=strstr(msgs,tags[i]);ck(p!=NULL,"summary");char*e=strchr(p,'\n');ck(e!=NULL,"summary end");printf("%.*s\n",(int)(e-p),p);}
 }
 stop(1);return 0;
}
