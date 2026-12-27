#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary one-inode 64×16 KiB schedule, actual SI observed for all three variants."""
from pathlib import Path
import sys,subprocess as sp
import si_fixture as sf
from v4 import setup
D=sf.D;base=sf.bas.base
from instrument import rep as R
def app(d):
 base.app(d);q=d/'app.c';s=q.read_text()
 s=R(s,'else module("/rust_ntfs.ko","");','else module("/rust_ntfs.ko",fast?"wal_pipeline=1":"wal_pipeline=0");')
 s=R(s,'fast?"experimental_redo_async,'+base.FLAGS+',experimental_redo_buffered_full_page":"experimental_redo_async,'+base.FLAGS+'"','"experimental_redo_async,'+base.FLAGS+',experimental_redo_buffered_full_page"')
 s='#include <sys/stat.h>\n'+s
 s=R(s,'struct io a=used();ck(!close(f),"close");', '''struct io a=used();struct stat stamps;ck(!fstat(f,&stamps),"accepted file times");ck(!close(f),"close");''')
 s=R(s,' printf("PACK_LAT ns=");',r''' printf("TIME_FINAL mt=%llu ct=%llu\n",((uint64_t)stamps.st_mtim.tv_sec+11644473600ULL)*10000000ULL+stamps.st_mtim.tv_nsec/100,((uint64_t)stamps.st_ctim.tv_sec+11644473600ULL)*10000000ULL+stamps.st_ctim.tv_nsec/100);
 printf("PACK_LAT ns=");''')
 q.write_text(s);x=d/'si-bench';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',q,'-o',x],check=True);return x.read_bytes()
def run():
 s=(D.parent/'packed-baseline/paired.py').read_text();s=s[s.index('def run(fullpage=False):'):s.index("if __name__=='__main__':")]
 s=R(s,'(2+18+4096)*B','(2+18+4096+4)*B')
 i=s.index("        src=d/'src';");j=s.index('        ko=g.build(src,k);',i);s=s[:i]+"        src=d/'src';setup(src)\n"+s[j:]
 s=R(s,"        for i,order in enumerate(orders,1):","        before=sf.counts(seed.read_bytes(),f['ids'][0])[3]\n        for i,order in enumerate(orders,1):")
 s=R(s,"out.append(rec);print('PACK_ROW',json.dumps(rec),flush=True);",'''out.append(rec);
                obs=re.search(r'TIME_FINAL mt=(\\d+) ct=(\\d+)',log);assert obs
                after=sf.counts(img.read_bytes(),f['ids'][0])[3];assert after[0]==before[0] and after[1:3]==tuple(map(int,obs.groups())) and all(after[i]!=before[i]for i in (1,2))
                reported={**rec,'driver':{'generic':'inline','fullpage':'pipeline','ntfs3':'ntfs3'}[which],'mtime_ticks':after[1],'ctime_ticks':after[2]}
                print('TIME_BENCH_ROW',json.dumps(reported),flush=True);''')
 scope={**vars(base),'app':app,'setup':setup,'sf':sf};exec(s,scope);scope['run'](True)
if __name__=='__main__':run()
