/* SPDX-License-Identifier: GPL-2.0-only
 * Appended to the exact qualified guest prefix by qualify_wide.py.
 * Every mode uses only its own synthetic regular-file virtual disk. */
static void expect_param(const char*param,int enabled){
 char path[128],x[8];int n=snprintf(path,sizeof(path),"/sys/module/rust_ntfs/parameters/%s",param);
 ck(n>0&&n<(int)sizeof(path),"parameter path");int fd=open(path,O_RDONLY);ck(fd>=0,"actual loaded parameter");
 ssize_t a=read(fd,x,sizeof(x));ck(a==2&&x[0]==(enabled?'Y':'N')&&x[1]=='\n'&&!close(fd),"actual module option");
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int bounded=flag("/bounded"),exact=flag("/home-exact"),good=flag("/wide-good"),cap=flag("/wide-cap"),
     write_fault=flag("/wide-write-fault"),flush_fault=flag("/wide-flush-fault"),partial=flag("/wide-partial"),
     cache=flag("/wide-cache"),race=flag("/wide-race"),open_only=flag("/wide-open");
 ck(good+cap+write_fault+flush_fault+partial+cache+race+open_only==1,"one wide case");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 int pf=open("/proc/sys/kernel/printk",O_WRONLY);ck(pf>=0&&write(pf,"3\n",2)==2&&!close(pf),"quiet");
 int fd=open("/dev/vda",O_RDONLY),ro=-1;ck(fd>=0&&!ioctl(fd,BLKROGET,&ro)&&ro==0&&!close(fd),"synthetic device mode");
 fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0,"module");
 char opts[512];int n=snprintf(opts,sizeof(opts),"standard_data_only=1 standard_direct_group=1 standard_direct_group_bounded=%d joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_validation_shadow=0 standard_control_grouped=1 standard_control_shadow=0 standard_log_batch=1 standard_direct_home_exact=%d standard_direct_home_shadow=0 standard_direct_wide=1",bounded,exact);
 ck(n>0&&n<(int)sizeof(opts)&&!syscall(SYS_finit_module,fd,opts,0)&&!close(fd),"wide module");
 ck(!mkdir("/sys",0700)||errno==EEXIST,"sys dir");ck(!mount("sysfs","/sys","sysfs",MS_RDONLY,NULL),"actual params");
 expect_param("standard_direct_group",1);expect_param("standard_direct_group_bounded",bounded);expect_param("standard_direct_wide",1);
 expect_param("standard_grouped",1);expect_param("standard_log_batch",1);expect_param("standard_control_grouped",1);
 expect_param("standard_validation_shadow",0);expect_param("standard_control_shadow",0);
 expect_param("standard_direct_home_exact",exact);expect_param("standard_direct_home_shadow",0);
 ck(!umount("/sys"),"sysfs unmount");
 printf("DIRECT_GROUP_WIDE_MODE enabled=1 bounded=%d exact=%d\n",bounded,exact);
 struct io boot=used();char modeopt[256],wrong[256];const char*baseopt=bounded?BOUND:OPT;
 n=snprintf(modeopt,sizeof(modeopt),"%s%s,standard_direct_group_wide",baseopt,exact?",standard_direct_group_home_exact":"");ck(n>0&&n<(int)sizeof(modeopt),"modeopt");
 if(open_only){
  n=snprintf(wrong,sizeof(wrong),"%s%s",baseopt,exact?",standard_direct_group_home_exact":"");ck(n>0&&n<(int)sizeof(wrong),"wrong wide");
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,wrong),EOPNOTSUPP,"missing explicit wide mount opt");
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS|MS_RDONLY,modeopt),EOPNOTSUPP,"RO mode denied");
  check_nowrites(boot,"mount negatives no writes");
 }
 ck(!mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,modeopt),"admitted wide group");
 int f=open(TARGET,O_WRONLY|O_DIRECT);ck(f>=0,"target direct write-only");struct stat st;ck(!fstat(f,&st)&&st.st_size==FULL,"exact size");
 check_nowrites(boot,"no writes at admission");
 uint64_t start=value_from("/wide-start"),first=value_from("/anchor-one"),second=value_from("/anchor-two"),off=value_from("/wide-cache-offset");
 ck(start<4096&&start+256<=4096&&first<4096&&second<4096&&first!=second&&
    (first<start||first>=start+256)&&(second<start||second>=start+256)&&off%B==0&&off>0&&off+B<(128ULL<<20),"independent synthetic coordinates");
 if(open_only){
  deny_open(TARGET,O_RDONLY);deny_open(TARGET,O_RDWR|O_DIRECT);deny_open(TARGET,O_WRONLY|O_DIRECT|O_DSYNC);
  reject(pwrite(f,data,257*B,0),EINVAL,"over wide max");
  reject(pwrite(f,data+1,256*B,0),EINVAL,"unaligned wide source");
  reject(pwrite(f,data,256*B,1),EINVAL,"unaligned wide offset");
  reject(pwrite(f,data,256*B,FULL-255*B),EOPNOTSUPP,"wide EOF crossing");
  ck(!fsync(f),"empty fence");check_nowrites(boot,"wide negatives no lower I/O");puts("DIRECT_GROUP_WIDE_NEGATIVES=PASS");
 }else if(good){
  accept(f,64,256,0x33);accept(f,128,65,0x44);accept(f,(unsigned)start,129,0x55);accept(f,3500,33,0x66);fence(f,0);
  accept(f,0,63,0x77);accept(f,64,64,0x88);accept(f,1500,127,0x99);accept(f,2000,128,0xab);accept(f,3000,255,0xbc);fence(f,0);
 }else if(cap){
  for(unsigned i=0;i<16;i++)accept(f,i*256,256,0x40+i);
  struct io a=used();reject(pwrite(f,data,B,0),EBUSY,"exact pending 4096-page cap");check_nowrites(a,"cap no lower I/O");fence(f,0);
  accept(f,0,1,0x89);fence(f,0);
 }else if(write_fault){
  accept(f,(unsigned)first,1,0x39);fence(f,0);accept(f,(unsigned)second,1,0x6a);
  memset(data,0xd1,129*B);struct io a=used();
  reject(pwrite(f,data,129*B,(off_t)start*B),EIO,"real later-extent wide WRITE EIO");
  struct io b=used();ck(b.fl==a.fl,"no early flush on wide failure");
  printf("DIRECT_GROUP_WIDE_FAULT sectors=%llu\n",b.wr-a.wr);terminal(f);
 }else if(flush_fault){
  accept(f,(unsigned)first,1,0x39);fence(f,0);accept(f,512,256,0x6a);reject(fsync(f),EIO,"actual wide group FLUSH EIO");terminal(f);
 }else if(partial){
  accept(f,(unsigned)first,1,0x39);
  unsigned char*mem=mmap(NULL,65*B,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
  ck(mem!=MAP_FAILED,"wide partial mapping");memset(mem,0x7b,65*B);ck(!mprotect(mem+64*B,B,PROT_NONE),"later extent user fault");
  struct io a=used();reject(pwrite(f,mem,65*B,(off_t)start*B),EFAULT,"actual wide partial GUP write");
  struct io b=used();ck(b.wr-a.wr==64*B/512&&b.fl==a.fl,"exact prefix 64 pages only");
  ck(!munmap(mem,65*B),"release mapping");printf("DIRECT_GROUP_WIDE_PARTIAL start=%llu sectors=%llu\n",(unsigned long long)start,b.wr-a.wr);terminal(f);
 }else if(cache){
  accept(f,(unsigned)first,1,0x39);
  int dev=open("/dev/vda",O_RDONLY);ck(dev>=0,"extra raw read opener only");
  struct io a=used();ck(pread(dev,data,B,off)==B,"actual buffered raw read of last wide requested page");
  struct io b=used();ck(b.rd>a.rd&&b.wr==a.wr&&b.fl==a.fl,"read only cache alias created");ck(!close(dev),"close raw read opener");
  a=used();reject(pwrite(f,data,129*B,(off_t)start*B),EOPNOTSUPP,"late-page cache alias blocks whole wide request");
  check_nowrites(a,"no lower write for wide cache alias");terminal(f);
 }else if(race){
  pthread_t th[4];struct racer rs[4];pthread_barrier_t bar;ck(!pthread_barrier_init(&bar,NULL,4),"barrier");
  struct io a=used();for(unsigned i=0;i<4;i++){rs[i]=(struct racer){.bar=&bar,.f=f,.index=i};ck(!pthread_create(&th[i],NULL,race_worker,&rs[i]),"thread");}
  for(unsigned i=0;i<4;i++)ck(!pthread_join(th[i],NULL)&&rs[i].ret==256*B,"wide group race receipt");
  ck(!pthread_barrier_destroy(&bar),"barrier end");struct io b=used();ck(b.wr-a.wr==4*256*B/512&&b.fl==a.fl,"exact 4 raced wide writes");fence(f,0);
 }
 ck(!close(f)&&!umount("/mnt"),"ordinary drain");
 struct io end=used();printf("DIRECT_GROUP_IO read_sectors=%llu write_sectors=%llu flushes=%llu\n",end.rd-boot.rd,end.wr-boot.wr,end.fl-boot.fl);
 int nr=klogctl(3,msgs,sizeof(msgs)-1);ck(nr>0,"summary");msgs[nr]=0;
 const char*tags[]={"STANDARD_MOUNT ","DIRECT_GROUP ","DIRECT_G1_SUMMARY ","DIRECT_G1_BIO ","DIRECT_G1_LIVE ","DIRECT_G1_FAIL ","DIRECT_GROUP_HOME ","DIRECT_GROUP_WIDE ","I/O error"};
 for(unsigned i=0;i<sizeof(tags)/sizeof(tags[0]);i++){char*p=strstr(msgs,tags[i]);if(p){char*e=strchr(p,'\n');ck(e!=NULL,"trace");printf("%.*s\n",(int)(e-p),p);}}
 stop(1);return 0;
}
