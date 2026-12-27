/* Compile after the range fixture's small guest helpers. Each writes one
 * 128 KiB syscall; explicit fsync and clean unmount are separate events. */
int main(void)
{
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 ctl("/proc/sys/kernel/printk","8\n");
 module("/rust_ntfs.ko","typed_delay_ms=60000");
 const int a=FIRST,b=SECOND,jobs[6][2]={{a-16,a+16},{b-16,-1},{b-16,-1},{a-16,-1},{a-8,b-16},{4032,-1}};
 const size_t n=16u<<20,wide=32*B;
 unsigned char *expect=malloc(n),*got=malloc(n);ck(expect&&got,"buf");
 int rf=open("/expected-0",O_RDONLY);ck(rf>=0&&read(rf,expect,n)==(ssize_t)n&&!close(rf),"initial");
 int call=0;
 for(unsigned m=0;m<4;m++){
  struct io old=used();
  ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"mount");
  int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");ck(pread(f,got,n,0)==(ssize_t)n&&!memcmp(got,expect,n),"cold full");
  if(m==0||m==2)for(unsigned g=m?3:0;g<(m?6:3);g++){
   for(unsigned j=0;j<2&&jobs[g][j]>=0;j++){
    size_t off=(size_t)jobs[g][j]*B;unsigned char *block=expect+off;call++;
    for(size_t k=0;k<wide;k++)block[k]=(unsigned char)(call*31+(k/B)*37+(k%B)*11);
    ck(pwrite(f,block,wide,(off_t)off)==(ssize_t)wide,"wide pwrite");
   }
   ck(!fsync(f),"ack");printf("FW_ACK %u\n",g+1);
  }
  ck(!close(f)&&!umount("/mnt"),"drain");struct io aft=used();if(m&1)ck(old.wr==aft.wr,"no-edit writes");
 }
 ck(call==8,"eight syscalls");puts("FRAGMENTED_WINDOW_WIDE=PASS SWAP_GUEST=PASS");stop(1);return 0;
}
