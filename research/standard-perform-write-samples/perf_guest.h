/* SPDX-License-Identifier: GPL-2.0-only */
/* Guest-only existing software CPU clock sampling. No perf sysctl,
 * permissions, host tracing or driver changes. Synthetic PID1 only. */
#include <linux/perf_event.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/syscall.h>
static int sample_fd=-1;
static struct perf_event_mmap_page *sample_meta;
static unsigned char *sample_ring;
static size_t sample_mmap_len,sample_size;
static unsigned long long sample_st,sample_et,sample_begin,sample_end;
static void sample_unavailable(const char *where){printf("PERF_UNAVAILABLE where=%s errno=%d\n",where,errno);stop(0);}
static void sample_symbols(void){
 FILE *fp=fopen("/proc/kallsyms","r");if(!fp)sample_unavailable("kallsyms");
 char line[512],name[160],mod[96],type;unsigned long long addr;
 while(fgets(line,sizeof(line),fp)){
  mod[0]=0;int n=sscanf(line,"%llx %c %159s %95s",&addr,&type,name,mod);if(n<3)continue;
  if(n==3&&!strcmp(name,"_stext"))sample_st=addr;
  if(n==3&&!strcmp(name,"_etext"))sample_et=addr;
  if(n==4&&!strcmp(mod,"[rust_ntfs]")&&!strcmp(name,"slf_write_begin"))sample_begin=addr;
  if(n==4&&!strcmp(mod,"[rust_ntfs]")&&!strcmp(name,"slf_write_end"))sample_end=addr;
 }
 ck(!fclose(fp),"kallsyms close");
 if(!sample_st||sample_et<=sample_st){errno=EACCES;sample_unavailable("symbol_addresses");}
 printf("PERF_MAP st=%016llx et=%016llx begin=%016llx end=%016llx\n",sample_st,sample_et,sample_begin,sample_end);
}
static void sample_setup(void){
 ck(getpid()==1,"isolated guest PID1");sample_symbols();
 struct perf_event_attr a={0};a.type=PERF_TYPE_SOFTWARE;a.size=sizeof(a);a.config=PERF_COUNT_SW_CPU_CLOCK;
 a.sample_period=200000;a.sample_type=PERF_SAMPLE_IP|PERF_SAMPLE_TID|PERF_SAMPLE_TIME;a.disabled=1;a.exclude_user=1;a.exclude_hv=1;a.wakeup_events=1;
 a.read_format=PERF_FORMAT_TOTAL_TIME_ENABLED|PERF_FORMAT_TOTAL_TIME_RUNNING;
 sample_fd=(int)syscall(SYS_perf_event_open,&a,0,-1,-1,PERF_FLAG_FD_CLOEXEC);
 if(sample_fd<0)sample_unavailable("perf_event_open");
 long ps=sysconf(_SC_PAGESIZE);ck(ps==4096,"guest page size");sample_mmap_len=(1u+128u)*(size_t)ps;
 sample_meta=mmap(NULL,sample_mmap_len,PROT_READ|PROT_WRITE,MAP_SHARED,sample_fd,0);
 if(sample_meta==MAP_FAILED)sample_unavailable("perf_mmap");
 uint64_t off=sample_meta->data_offset,sz=sample_meta->data_size;
 ck(off>=(uint64_t)ps&&off<=sample_mmap_len&&sz&&!(sz&(sz-1))&&sz<=sample_mmap_len-off,"perf ring bounds");
 sample_ring=(unsigned char *)sample_meta+off;sample_size=(size_t)sz;
 ck(!ioctl(sample_fd,PERF_EVENT_IOC_RESET,0),"perf reset");
 printf("PERF_CONFIG period_ns=200000 ring_bytes=%zu kernel_only=1\n",sample_size);
}
static void sample_set(int on){ck(!ioctl(sample_fd,on?PERF_EVENT_IOC_ENABLE:PERF_EVENT_IOC_DISABLE,0),"perf event switch");}
static void sample_copy(uint64_t at,void *dst,size_t bytes){
 size_t pos=(size_t)(at&(sample_size-1)),left=sample_size-pos,first=bytes<left?bytes:left;
 memcpy(dst,sample_ring+pos,first);if(bytes>first)memcpy((unsigned char *)dst+first,sample_ring,bytes-first);
}
static void sample_dump(void){
 struct {uint64_t value,enabled,running;} counter;
 ck(read(sample_fd,&counter,sizeof(counter))==(ssize_t)sizeof(counter),"perf read counter");
 uint64_t head=__atomic_load_n(&sample_meta->data_head,__ATOMIC_ACQUIRE),tail=sample_meta->data_tail;
 unsigned count=0,lost=0,throttle=0,other=0,bad=0;
 ck(head>=tail&&head-tail<=sample_size,"perf ring no overrun");puts("PERF_SAMPLES_BEGIN");
 while(tail<head){
  struct perf_event_header hdr;ck(head-tail>=sizeof(hdr),"perf header bytes");sample_copy(tail,&hdr,sizeof(hdr));
  ck(hdr.size>=sizeof(hdr)&&hdr.size<=head-tail,"perf record bounds");
  if(hdr.type==PERF_RECORD_SAMPLE){
   struct {uint64_t ip;uint32_t pid,tid;uint64_t time;} s;
   ck(hdr.size==sizeof(hdr)+sizeof(s),"perf exact sample ABI");sample_copy(tail+sizeof(hdr),&s,sizeof(s));
   if(s.pid!=1||s.tid!=1||(hdr.misc&PERF_RECORD_MISC_CPUMODE_MASK)!=PERF_RECORD_MISC_KERNEL||!s.ip)bad++;
   else{printf("PERF_IP %016llx\n",(unsigned long long)s.ip);count++;}
  }else if(hdr.type==PERF_RECORD_LOST||hdr.type==PERF_RECORD_LOST_SAMPLES)lost++;
  else if(hdr.type==PERF_RECORD_THROTTLE||hdr.type==PERF_RECORD_UNTHROTTLE)throttle++;
  else other++;
  tail+=hdr.size;
 }
 puts("PERF_SAMPLES_END");__atomic_store_n(&sample_meta->data_tail,tail,__ATOMIC_RELEASE);
 printf("PERF_RESULT samples=%u lost_records=%u throttle_records=%u unknown_records=%u bad_samples=%u value_ns=%llu enabled_ns=%llu running_ns=%llu\n",count,lost,throttle,other,bad,(unsigned long long)counter.value,(unsigned long long)counter.enabled,(unsigned long long)counter.running);
 ck(!munmap(sample_meta,sample_mmap_len)&&!close(sample_fd),"perf close");
 ck(count>0&&!lost&&!throttle&&!other&&!bad&&counter.running>0&&counter.enabled>=counter.running,"complete kernel-only software samples");
}
