#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Common guest process CPU and diskstats service-time accounting."""
import re
def attach(prefix,s):
    def sub(v,a,b):
        assert v.count(a)==1,(a,v.count(a));return v.replace(a,b)
    prefix=sub(prefix,'struct io{unsigned long long rd,wr,fl;};','struct io{unsigned long long rd,wr,fl,rdms,wrms,flms;};')
    prefix=sub(prefix,'v[2],v[6],v[15]','v[2],v[6],v[15],v[3],v[7],v[16]')
    s=sub(s,'int main(void){','''static unsigned long long cpu_ns(void){
 struct timespec t;ck(!clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&t),"process CPU");
 return t.tv_sec*1000000000ULL+t.tv_nsec;
}
int main(void){''')
    s=sub(s,'struct io boot=used();uint64_t begin=ns();','struct io boot=used();uint64_t begin=ns(),cb=cpu_ns();')
    s=sub(s,'struct io pre=used();uint64_t start=ns();last=start;','struct io pre=used();uint64_t start=ns(),cs=cpu_ns();last=start;')
    s=sub(s,'ck(!close(f)&&!umount("/mnt"),"ordinary drain");','uint64_t cd=cpu_ns();ck(!close(f)&&!umount("/mnt"),"ordinary drain");')
    s=sub(s,'uint64_t end=ns();struct io z=used();','''uint64_t end=ns(),ce=cpu_ns();struct io z=used();
 printf("GP_CPU mount_ns=%llu warm_ns=%llu drain_ns=%llu\\n",
 (unsigned long long)(cs-cb),(unsigned long long)(ce-cs),(unsigned long long)(ce-cd));
 printf("GP_DISK mount_read_ms=%llu mount_write_ms=%llu mount_flush_ms=%llu warm_read_ms=%llu warm_write_ms=%llu warm_flush_ms=%llu\\n",
 pre.rdms-boot.rdms,pre.wrms-boot.wrms,pre.flms-boot.flms,z.rdms-pre.rdms,z.wrms-pre.wrms,z.flms-pre.flms);''')
    return prefix,s
def collect(log):
    out=[]
    for tag in ('CPU','DISK'):
        found=re.findall(r'GP_'+tag+r' ([^\r\n]+)',log);assert len(found)==1
        out.append({k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',found[0])})
    return out
