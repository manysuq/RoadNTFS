#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same-seed primary vs diagnostic duplicate qualification, same exact module.
All existing raw/native/BIO/live/group/fence/absence assertions retained."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-direct-group-kernel';p=P/'test.py';g=P/'guest.c'
raw=p.read_bytes();guest=g.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='9d868207983d297338b2012b29558dd786ac7207dc80bacea8af2689c369ca9f'
assert hashlib.sha256(guest).hexdigest()=='40e9fed1db3dc488ca67a33197f502e1e282425e8010b220c1206e7ed4405f64'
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
gs('int bounded=flag("/bounded")','int primary=flag("/exact-primary"),bounded=flag("/bounded")')
gs('standard_validation_shadow=1 standard_control_grouped=1 standard_control_shadow=1 standard_log_batch=1",!disabled,bounded);','standard_validation_shadow=%d standard_control_grouped=1 standard_control_shadow=%d standard_log_batch=1",!disabled,bounded,!primary,!primary);')
gs('struct io boot=used();const char*modeopt=bounded?BOUND:OPT;', '''ck(!mkdir("/sys",0700)||errno==EEXIST,"sys dir");ck(!mount("sysfs","/sys","sysfs",MS_RDONLY,NULL),"sysfs actual bool read");
 expect_param("standard_grouped",1);expect_param("standard_log_batch",1);expect_param("standard_control_grouped",1);
 expect_param("standard_validation_shadow",!primary);expect_param("standard_control_shadow",!primary);
 ck(!umount("/sys"),"sysfs unmount");
 printf("DIRECT_GROUP_PRIMARY primary=%d validation_shadow=%d control_shadow=%d grouped=1 log_batch=1 control_grouped=1\\n",primary,!primary,!primary);
 struct io boot=used();const char*modeopt=bounded?BOUND:OPT;''')
ts('z=Path(tmp);native=sm.stock_init(z);exe=z/\'pid1\';subprocess.run','z=Path(tmp);native=sm.stock_init(z);exe=z/\'pid1\';guest_path=z/\'primary_guest.c\';guest_path.write_text(guest_src);subprocess.run')
ts("str(H/'guest.c')","str(guest_path)")
ts('for arm in a.arm:', 'for arm,primary in __import__(\'itertools\').product(a.arm,(False,True)):')
ts("flags=[('bounded',0o100400,b'1',0,0)]if arm=='bounded'else[]", "flags=([('bounded',0o100400,b'1',0,0)]if arm=='bounded'else[])+([('exact-primary',0o100400,b'1',0,0)]if primary else[])")
ts("w=d/f'{arm}-{mode}'", "w=d/f'{arm}-{int(primary)}-{mode}'")
ts("row=dict(density=density,mode=mode,arm=arm,module_sha256=sha(ko)","settings=F(log,'DIRECT_GROUP_PRIMARY');assert settings==dict(primary=int(primary),validation_shadow=int(not primary),control_shadow=int(not primary),grouped=1,log_batch=1,control_grouped=1),settings\n    row=dict(density=density,mode=mode,arm=arm,exact_primary=primary,loaded_validation=settings,module_sha256=sha(ko)")
ts("g=F(relog,'DIRECT_GROUP');assert", "assert F(relog,'DIRECT_GROUP_PRIMARY')==settings\n     g=F(relog,'DIRECT_GROUP');assert")
ts("'DIRECT_GROUP_ROW '","'DIRECT_GROUP_PRIMARY_ROW '")
ts("'DIRECT_GROUP_PASS'","'DIRECT_GROUP_PRIMARY_PASS'")
def run(t=t,s=s):
 exec(compile(t,str(p),'exec'),{'__file__':str(p),'__name__':'__main__','guest_src':s})
if __name__=='__main__':run()
