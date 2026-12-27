/* Injected after standard disposable guest helpers and fixed positive test cases. */
struct job {unsigned off,n;};
static unsigned char pattern(unsigned rank,unsigned j){return (unsigned char)(rank*57+(j/B)*29+(j%B)*5);}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 unsigned char *expect=malloc(VISIBLE),*actual=malloc(VISIBLE+1);ck(expect&&actual,"buffer");int f=open("/expected",O_RDONLY);ck(f>=0&&read(f,expect,VISIBLE)==VISIBLE&&!close(f),"seed");
 module("/rust_ntfs.ko","typed_delay_ms=60000");int rank=0;struct timespec final={0};
 const struct job groups[6][2]=JOBS;
 for (unsigned m=0;m<4;m++){
  ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"mount");
  f=open("/mnt/stream.bin",O_RDWR);struct stat st;ck(f>=0&&!fstat(f,&st)&&st.st_size==VISIBLE,"unchanged logical EOF");
  ck(pread(f,actual,VISIBLE+1,0)==VISIBLE&&!memcmp(actual,expect,VISIBLE)&&pread(f,actual,1,VISIBLE)==0,"cold logical DATA");
  if(rank)ck(st.st_mtim.tv_sec==final.tv_sec&&st.st_mtim.tv_nsec==final.tv_nsec&&st.st_ctim.tv_sec==final.tv_sec&&st.st_ctim.tv_nsec==final.tv_nsec,"cold SI");
  if(m==0||m==2)for(unsigned g=m?3:0;g<(m?6:3);g++){
   for(unsigned j=0;j<2&&groups[g][j].n;j++){
    const struct job o=groups[g][j];rank++;struct timespec now={2000000000L-rank*7200L,765432100};ck(!clock_settime(CLOCK_REALTIME,&now),"test clock");
    for(unsigned i=0;i<o.n;i++)expect[o.off+i]=pattern(rank,i);
    ck(pwrite(f,expect+o.off,o.n,o.off)==o.n,"ordinary partial overwrite");
    ck(!fstat(f,&st)&&st.st_mtim.tv_sec==now.tv_sec&&st.st_ctim.tv_sec==now.tv_sec&&st.st_ctim.tv_nsec==st.st_mtim.tv_nsec&&st.st_size==VISIBLE,"live SI");final=st.st_mtim;
    printf("EOF_MARK %d %lld %lu\n",rank,(long long)final.tv_sec,(unsigned long)final.tv_nsec);
   }
   ck(!fsync(f),"durable DATA");ck(pread(f,actual,VISIBLE+1,0)==VISIBLE&&!memcmp(actual,expect,VISIBLE),"post-ACK data");printf("EOF_ACK %u\n",g);
  }
  ck(!close(f)&&!umount("/mnt"),"normal close");
 }
 puts("MATCHED_EOF=PASS SWAP_GUEST=PASS");stop(1);return 0;
}
