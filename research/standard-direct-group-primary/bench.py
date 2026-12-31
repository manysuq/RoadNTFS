#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same-cadence bounded exact shadow vs bounded exact primary vs ntfs3.
Ordinary timed matrix uses EXACT SAME qualified normal group module."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-direct-group-kernel';p=P/'bench.py';g=P/'bench_guest.c'
raw=p.read_bytes();guest=g.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='9d9a703d355fed5a51e4ad3623fd1e4c0b171002803274957e79b1e7f15bb1df'
assert hashlib.sha256(guest).hexdigest()=='e5567f64dfc9ab6ceb0e7bd208097fe0cb32b903d09d003b250c839bf4768688'
s=guest.decode();t=raw.decode()
def gs(a,b):
 global s
 assert s.count(a)==1,(a,s.count(a));s=s.replace(a,b)
def ts(a,b):
 global t
 assert t.count(a)==1,(a,t.count(a));t=t.replace(a,b)
gs('int main(void){','''static void expect_param(const char*param,int enabled){
 char path[128],x[8];int n=snprintf(path,sizeof(path),"/sys/module/rust_ntfs/parameters/%s",param);
 ck(n>0&&n<(int)sizeof(path),"parameter path");int fd=open(path,O_RDONLY);
 ck(fd>=0,"read actual loaded module parameter");ssize_t a=read(fd,x,sizeof(x));
 ck(a==2&&x[0]==(enabled?'Y':'N')&&x[1]=='\\n'&&!close(fd),"actual exact validation setting");
}
int main(void){''')
gs('bounded=access("/bounded",F_OK)==0;', 'bounded=access("/bounded",F_OK)==0,primary=access("/exact-primary",F_OK)==0;')
gs(''' else module("/rust_ntfs.ko",bounded?''',''' else if(primary){
  ck(bounded,"exact primary only in bounded experiment");
  module("/rust_ntfs.ko","standard_data_only=1 standard_direct_group=1 standard_direct_group_bounded=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_validation_shadow=0 standard_control_grouped=1 standard_control_shadow=0 standard_log_batch=1");
 }else module("/rust_ntfs.ko",bounded?''')
gs(' struct timespec w={2000000000L,0};', ''' if(!stock){
  ck(!mkdir("/sys",0700)||errno==EEXIST,"sys dir");ck(!mount("sysfs","/sys","sysfs",MS_RDONLY,NULL),"sysfs actual bool read");
  expect_param("standard_grouped",1);expect_param("standard_log_batch",1);expect_param("standard_control_grouped",1);
  expect_param("standard_validation_shadow",!primary);expect_param("standard_control_shadow",!primary);
  ck(!umount("/sys"),"sysfs unmount");
  printf("DIRECT_GROUP_PRIMARY primary=%d validation_shadow=%d control_shadow=%d grouped=1 log_batch=1 control_grouped=1\\n",primary,!primary,!primary);
 }
 struct timespec w={2000000000L,0};''')
ts("+(H/'bench_guest.c').read_text()", "+guest_src")
ts("order=['road-full','road-bounded','ntfs3-direct']", "order=['road-bounded','road-primary','ntfs3-direct']")
ts("if mode=='road-bounded':entries.append(('bounded',0o100400,b'1',0,0))", "if mode in ('road-bounded','road-primary'):entries.append(('bounded',0o100400,b'1',0,0))\n      if mode=='road-primary':entries.append(('exact-primary',0o100400,b'1',0,0))")
ts("bounded=mode=='road-bounded'", "bounded=mode in ('road-bounded','road-primary')\n       primary=mode=='road-primary';settings=F(log,'DIRECT_GROUP_PRIMARY');assert settings==dict(primary=int(primary),validation_shadow=int(not primary),control_shadow=int(not primary),grouped=1,log_batch=1,control_grouped=1),settings")
ts("row.update(summary=s,group=g,bio=b,live=l,exact_whole_image=True)","row.update(summary=s,group=g,bio=b,live=l,exact_whole_image=True,loaded_validation=settings)")
ts("'DIRECT_GROUP_BENCH_ROW '","'DIRECT_GROUP_PRIMARY_BENCH_ROW '")
ts("'DIRECT_GROUP_BENCH_PASS'","'DIRECT_GROUP_PRIMARY_BENCH_PASS'")
def run(t=t,s=s):
 exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':'__main__','guest_src':s})
if __name__=='__main__':run()
