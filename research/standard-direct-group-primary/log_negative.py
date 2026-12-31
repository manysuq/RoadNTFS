#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""One late nonempty LogFile byte on a disposable pre-mount fixture.
Same image for primary-only and diagnostic duplicate, zero guest writes."""
import sys
from qualify import s,t,run
assert '--mode' not in sys.argv;sys.argv.extend(['--mode','open-only'])
def gs(x,y):
 global s
 assert s.count(x)==1,(x,s.count(x));s=s.replace(x,y)
def ts(x,y):
 global t
 assert t.count(x)==1,(x,t.count(x));t=t.replace(x,y)
gs(''' if(open_only){
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,"standard_data_only")''',''' if(flag("/bad-log")){
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,modeopt),EOPNOTSUPP,"nonempty late native LogFile byte");
  check_nowrites(boot,"bad initial log no writes or flush");puts("DIRECT_GROUP_BAD_LOG=PASS");stop(1);
 }
 if(open_only){
  reject(mount("/dev/vda","/mnt","rntfsdirectgrp",FLAGS,"standard_data_only")''')
ts("  entries=[('dev',", "  log_rec_at=nt.mapstart(mft_runs,2*1024,1024,B);logrec=nt.rec_decode(seed[log_rec_at:log_rec_at+1024],512);logruns=nt.data(logrec)[3]\n  logoff=nt.mapstart(logruns,len(prior['$LogFile'])-1,1,B);assert seed[logoff]==255\n  badseed=bytearray(seed);badseed[logoff]^=1;badseed=bytes(badseed);badlog=bytearray(prior['$LogFile']);badlog[-1]^=1\n  entries=[('dev',")
ts("with im.open('xb')as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())","with im.open('xb')as fp:fp.write(badseed);fp.flush();os.fsync(fp.fileno())")
ts("entries+flags+[(mode,0o100400,b'1',0,0)]", "entries+flags+[(mode,0o100400,b'1',0,0),('bad-log',0o100400,b'1',0,0)]")
where=t.index('    changed={}');t=t[:where]+'''    assert 'DIRECT_GROUP_BAD_LOG=PASS'in log and 'STANDARD_MOUNT native_initial=1'not in log
    raw=im.read_bytes();assert raw==badseed and sm.native_records(raw,f['ids'])==records
    for name,val in prior.items():assert nt.cli('ntfscat',str(im),'/'+name)==(badlog if name=='$LogFile'else val),name
    settings=F(log,'DIRECT_GROUP_PRIMARY');assert settings==dict(primary=int(primary),validation_shadow=int(not primary),control_shadow=int(not primary),grouped=1,log_batch=1,control_grouped=1),settings
    print('DIRECT_GROUP_PRIMARY_LOG_ROW '+json.dumps(dict(density=density,arm=arm,exact_primary=primary,loaded_validation=settings,clean_seed_sha256=sha(seed),bad_seed_sha256=sha(badseed),raw_sha256=sha(raw),log_byte=logoff,module_sha256=sha(ko),guest_sha256=sha(exe.read_bytes()),whole_unchanged=True,native_records=True,zero_guest_write_flush=True,admission_refused=True)),flush=True);im.unlink()
print('DIRECT_GROUP_PRIMARY_LOG_PASS',flush=True)
'''
run(t,s)
