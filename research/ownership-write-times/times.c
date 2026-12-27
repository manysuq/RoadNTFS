#include <sys/stat.h>
/* An ordinary positive current-time and DATA persistence observation. No
 * filesystem timestamp is set explicitly: only independent guest wall time. */
static void observation(const char *driver,const char *label,int fd){
 struct stat s;struct timespec rt;
 ck(!fstat(fd,&s),"fstat");ck(!clock_gettime(CLOCK_REALTIME,&rt),"wall");
 printf("ORDINARY_FILE_TIMES driver=%s stage=%s size=%lld mtime=%lld:%09lu ctime=%lld:%09lu wall=%lld:%09lu\n",driver,label,(long long)s.st_size,(long long)s.st_mtim.tv_sec,(unsigned long)s.st_mtim.tv_nsec,(long long)s.st_ctim.tv_sec,(unsigned long)s.st_ctim.tv_nsec,(long long)rt.tv_sec,(unsigned long)rt.tv_nsec);
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");ctl("/proc/sys/kernel/printk","3\n");
 int road=access("/use-road",F_OK)==0;const char *name=road?"road":"stock";
 module("/nls_utf8.ko","");module("/ntfs3.ko","");
 if(road)module("/rust_ntfs.ko","typed_delay_ms=60000");
 ck(!mount("/dev/vda","/mnt",road?"rustntfs":"ntfs3",MS_NOSUID|MS_NODEV|MS_NOATIME,road?"experimental_overwrite":"iocharset=utf8"),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"writer");observation(name,"before",f);
 for(unsigned e=0;e<2;e++){
  struct timespec stamp={.tv_sec=(time_t)(1900000000+e*600),.tv_nsec=0};ck(!clock_settime(CLOCK_REALTIME,&stamp),"set disposable guest wall clock");
  unsigned char page[8192];for(unsigned j=0;j<sizeof(page);j++)page[j]=(unsigned char)(e*31+j*19);
  ck(pwrite(f,page,sizeof(page),(off_t)(32+e*2)*B)==sizeof(page),"pwrite");
  observation(name,e?"after_pwrite2":"after_pwrite1",f);ck(!fsync(f),"fsync");observation(name,e?"after_fsync2":"after_fsync1",f);
 }
 ck(!close(f),"close");ck(!umount("/mnt"),"drain");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOATIME,"iocharset=utf8"),"stock closed handoff");
 f=open("/mnt/stream.bin",O_RDONLY);ck(f>=0,"native read");observation(name,"stock_reopen",f);
 for(unsigned e=0;e<2;e++){unsigned char page[8192];ck(pread(f,page,sizeof(page),(off_t)(32+e*2)*B)==sizeof(page),"native read data");for(unsigned j=0;j<sizeof(page);j++)ck(page[j]==(unsigned char)(e*31+j*19),"native payload");}
 ck(!close(f)&&!umount("/mnt"),"native close");stop(1);return 0;
}
