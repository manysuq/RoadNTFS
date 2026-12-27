/* SPDX-License-Identifier: GPL-2.0-only */
#include <sys/stat.h>
static uint64_t ticks(struct timespec t){return ((uint64_t)t.tv_sec+11644473600ULL)*10000000ULL+t.tv_nsec/100;}
int main(void){
 if(getpid()!=1)return 125;setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","7\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 unsigned prep=access("/prepare",F_OK)==0,win=access("/wide",F_OK)==0,native=access("/ntfs3.ko",F_OK)==0;
 if(native){module("/nls_utf8.ko","");module("/ntfs3.ko","");}else module("/rust_ntfs.ko",win?"wal_pipeline=1 mft_window=1":"wal_pipeline=1 mft_window=0");
 uint64_t boot=ns();struct io be=used();ck(!mount("/dev/vda","/mnt",native?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,native?"iocharset=utf8":prep?"experimental_redo_async_init,GEN_FLAGS":"experimental_redo_async,GEN_FLAGS,experimental_redo_buffered_full_page"),"mount");
 if(prep){ck(!umount("/mnt"),"prepared");stop(1);}
 int fd[6];uint64_t times[6]={},pwrite_ns[12]={},ack_ns[12]={};unsigned char bytes[16384];struct io start_io=used();uint64_t start=ns();
 for(unsigned k=0;k<6;k++){char nm[64];snprintf(nm,sizeof(nm),"/mnt/lane%u.bin",k);fd[k]=open(nm,O_RDWR);ck(fd[k]>=0,"open existing");}
 for(unsigned e=0;e<12;e++){
   unsigned k=e%6;off_t off=(e+3)*4096;
   for(unsigned j=0;j<sizeof(bytes);j++)bytes[j]=(e*73+j*13+(j/4096)*11)&255;
   uint64_t t=ns();ck(pwrite(fd[k],bytes,sizeof(bytes),off)==sizeof(bytes),"pwrite");pwrite_ns[e]=ns()-t;
   ck(!fsync(fd[k]),"fsync");ack_ns[e]=ns()-t;struct stat st;ck(!fstat(fd[k],&st),"fstat");times[k]=ticks(st.st_mtim);ck(times[k]==ticks(st.st_ctim),"SI");
 }
 for(unsigned i=0;i<6;i++)ck(!close(fd[i]),"close");ck(!umount("/mnt"),"final drain");
 uint64_t end=ns();struct io en=used();printf("CENSUS_TIME total=%llu cold=%llu rd=%llu wr=%llu fl=%llu cold_rd=%llu\n",(unsigned long long)(end-start),(unsigned long long)(end-boot),en.rd-start_io.rd,en.wr-start_io.wr,en.fl-start_io.fl,en.rd-be.rd);
 for(unsigned i=0;i<12;i++)printf("CENSUS_CALL seq=%u pwrite=%llu ack=%llu\n",i,(unsigned long long)pwrite_ns[i],(unsigned long long)ack_ns[i]);
 for(unsigned i=0;i<6;i++)printf("CENSUS_SI k=%u ticks=%llu\n",i,(unsigned long long)times[i]);
 stop(1);return 0;
}
