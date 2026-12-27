static void mount_pair(unsigned o){
 const char *dev=o?"/dev/vdb":"/dev/vda",*where=o?"/b":"/a";
 ck(!mount(dev,where,"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"mount local");
}
static unsigned char media_byte(int call,size_t k){return (unsigned char)(call*31+(k/B)*37+(k%B)*11);}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 const int a[2]={512,384},b[2]={2048,1536};const size_t n=16u<<20,wide=32*B;
 unsigned char *expect[2]={malloc(n),malloc(n)},*actual=malloc(n);int fd[2],call[2]={0,0};
 ck(expect[0]&&expect[1]&&actual,"allocation");int rf=open("/expected",O_RDONLY);ck(rf>=0&&read(rf,expect[0],n)==(ssize_t)n&&!close(rf),"initial");memcpy(expect[1],expect[0],n);
 module("/rust_ntfs.ko","typed_delay_ms=60000");
 for(unsigned m=0;m<4;m++){
  unsigned first=m&1;mount_pair(first);mount_pair(first^1);
  for(unsigned o=0;o<2;o++){
   fd[o]=open(o?"/b/stream.bin":"/a/stream.bin",O_RDWR);
   ck(fd[o]>=0&&pread(fd[o],actual,n,0)==(ssize_t)n&&!memcmp(actual,expect[o],n),"live independent target");
   ck(access(o?"/b/lab-reserved.bin":"/a/lab-reserved.bin",F_OK)<0&&errno==ENOENT,"private reserve");
  }
  if(m==0||m==2)for(unsigned g=m?3:0;g<(m?6:3);g++)for(unsigned inner=0;inner<2;inner++){
   unsigned o=((g&1)^inner);const int jobs[6][2]={{a[o]-16,a[o]+16},{b[o]-16,-1},{b[o]-16,-1},{a[o]-16,-1},{a[o]-8,b[o]-16},{4032,-1}};
   for(unsigned j=0;j<2&&jobs[g][j]>=0;j++){
    size_t off=(size_t)jobs[g][j]*B;unsigned char* p=expect[o]+off;call[o]++;
    for(size_t k=0;k<wide;k++)p[k]=media_byte(call[o],k);
    ck(pwrite(fd[o],p,wide,(off_t)off)==(ssize_t)wide,"ordinary wide");}
   ck(!fsync(fd[o]),"independent fsync");printf("DUAL_ACK %u %u\n",o,g);
  }
  ck(!close(fd[first])&&!umount(first?"/b":"/a"),"close one");
  unsigned other=first^1;ck(pread(fd[other],actual,n,0)==(ssize_t)n&&!memcmp(actual,expect[other],n),"other survives peer unmount");
  ck(!close(fd[other])&&!umount(other?"/b":"/a"),"close other");
 }
 ck(call[0]==8&&call[1]==8,"calls");puts("MOUNT_LOCAL_DUAL_PASS SWAP_GUEST=PASS");stop(1);return 0;
}
