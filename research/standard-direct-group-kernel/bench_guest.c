/* SPDX-License-Identifier: GPL-2.0-only
 * Identical prepared O_WRONLY|O_DIRECT pwrite/fsync cadence; compare
 * full-each-request vs explicit bounded NORMAL group vs stock. */
#include <sys/stat.h>
#include <sys/klog.h>
#define C_MAX 256
#define W_MAX (128*1024)
static unsigned char in[C_MAX][W_MAX] __attribute__((aligned(B)));
static uint64_t pw[C_MAX],sy[C_MAX];
static char msgs[1<<20];
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int stock=access("/nls_utf8.ko",F_OK)==0,random=access("/random",F_OK)==0,bounded=access("/bounded",F_OK)==0;
 unsigned calls=random?256:128,width=random?B:32*B,step=access("/group128",F_OK)==0?128:access("/group1",F_OK)==0?1:4,groups=0;
 ck(calls%step==0,"equal cadence");
 for(unsigned e=0;e<calls;e++)for(unsigned i=0;i<width;i++)in[e][i]=(unsigned char)((e+1)*57+(i/B)*29+(i%B)*5);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 if(stock){module("/nls_utf8.ko","");module("/ntfs3.ko","");}
 else module("/rust_ntfs.ko",bounded?
  "standard_data_only=1 standard_direct_group=1 standard_direct_group_bounded=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_validation_shadow=1 standard_control_grouped=1 standard_control_shadow=1 standard_log_batch=1":
  "standard_data_only=1 standard_direct_group=1 standard_direct_group_bounded=0 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_validation_shadow=1 standard_control_grouped=1 standard_control_shadow=1 standard_log_batch=1");
 struct timespec w={2000000000L,0};ck(!clock_settime(CLOCK_REALTIME,&w),"controlled baseline clock");
 const char*opt=stock?"iocharset=utf8":bounded?"standard_data_only,standard_direct_group_no_raw_metadata_writers,standard_direct_group_bounded":"standard_data_only,standard_direct_group_no_raw_metadata_writers";
 struct io boot=used();uint64_t mount_at=ns();
 ck(!mount("/dev/vda","/mnt",stock?"ntfs3":"rntfsdirectgrp",MS_NOSUID|MS_NODEV|MS_NOATIME,opt),"mount");
 int f=open("/mnt/stream.bin",O_WRONLY|O_DIRECT);ck(f>=0,"O_DIRECT target");struct stat st;ck(!fstat(f,&st)&&st.st_size==16777216&&(fcntl(f,F_GETFL)&O_DIRECT),"size and flag");
 struct io pre=used();uint64_t start=ns(),sum_pw=0,sum_fs=0;
 for(unsigned e=0;e<calls;e++){
  off_t pos=random?(off_t)((17u+31u*e)%4096u)*B:(off_t)e*width;
  uint64_t a=ns();ck(pwrite(f,in[e],width,pos)==width,"pwrite");uint64_t b=ns();sum_pw+=(pw[e]=b-a);
  if((e+1)%step==0){uint64_t t=ns();ck(!fsync(f),"fsync");sum_fs+=(sy[groups++]=ns()-t);}
 }
 uint64_t done=ns();struct io measured=used();ck(!fstat(f,&st)&&st.st_size==16777216&&groups==calls/step,"unchanged logical size/cadence");
 uint64_t mt=((uint64_t)st.st_mtim.tv_sec+11644473600ULL)*10000000ULL+st.st_mtim.tv_nsec/100,ct=((uint64_t)st.st_ctim.tv_sec+11644473600ULL)*10000000ULL+st.st_ctim.tv_nsec/100;
 uint64_t drain=ns();ck(!close(f)&&!umount("/mnt"),"ordinary drain");uint64_t end=ns();struct io z=used();
 printf("DIRECT_GROUP_BENCH calls=%u bytes=%u step=%u groups=%u mount_open_ns=%llu work_ns=%llu pwrite_ns=%llu fsync_ns=%llu drain_ns=%llu total_ns=%llu work_read_sectors=%llu work_write_sectors=%llu work_flush=%llu final_write_sectors=%llu final_flush=%llu mt=%llu ct=%llu\n",
 calls,calls*width,step,groups,(unsigned long long)(start-mount_at),(unsigned long long)(done-start),(unsigned long long)sum_pw,(unsigned long long)sum_fs,(unsigned long long)(end-drain),(unsigned long long)(end-mount_at),
 measured.rd-pre.rd,measured.wr-pre.wr,measured.fl-pre.fl,z.wr-boot.wr,z.fl-boot.fl,(unsigned long long)mt,(unsigned long long)ct);
 for(unsigned i=0;i<calls;i++)printf("DIRECT_GROUP_CALL %u %llu\n",i,(unsigned long long)pw[i]);
 for(unsigned i=0;i<groups;i++)printf("DIRECT_GROUP_FS %u %llu\n",i,(unsigned long long)sy[i]);
 if(!stock){
  int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"log");msgs[nr]=0;const char*tags[]={"DIRECT_G1_SUMMARY ","DIRECT_G1_BIO ","DIRECT_GROUP ","DIRECT_G1_LIVE "};
  for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){char*p=strstr(msgs,tags[i]);ck(p!=NULL,"summary");char*e=strchr(p,'\n');ck(e!=NULL,"summary end");printf("%.*s\n",(int)(e-p),p);}
 }
 stop(1);return 0;
}
