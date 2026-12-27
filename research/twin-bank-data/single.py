#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""64 x 16 KiB sequential buffered overwrites of ONE file; all 64 fsyncs isolated."""
from pathlib import Path
import sys,subprocess as sp
D=Path(__file__).resolve().parent
import bank
from instrument import rep
# bank imports the multi-file source generator, not this run's benchmark.
sys.path.insert(0,str(D.parent/'packed-baseline'))
import paired as base
def app(d):
 base.app(d);q=d/'app.c';s=q.read_text()
 s=rep(s,'else module("/rust_ntfs.ko","");','else module("/rust_ntfs.ko",fast?"wal_pipeline=1":"wal_pipeline=0");')
 s=rep(s,'fast?"experimental_redo_async,'+base.FLAGS+',experimental_redo_buffered_full_page":"experimental_redo_async,'+base.FLAGS+'"','"experimental_redo_async,'+base.FLAGS+',experimental_redo_buffered_full_page"')
 # Read the kernel log only after the timed unmount; unchanged quiet console.
 s="#include <sys/klog.h>\n"+s
 s=rep(s,' printf("PACK_LAT ns=");',r''' if(!native){static char logbuf[262144];int n=klogctl(3,logbuf,sizeof(logbuf)-1);ck(n>0,"kernel log read");logbuf[n]=0;char *line=strstr(logbuf,"RNTFS_BUFFERED calls=64 ");ck(line!=NULL,"writeback counters");char *end=strchr(line,'\n');if(end)*end=0;printf("BANK_COUNTER %s\n",line);}
 printf("PACK_LAT ns=");''')
 q.write_text(s);xx=d/'bank-app';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',q,'-o',xx],check=True);return xx.read_bytes()
def run():
 s=(D.parent/'packed-baseline/paired.py').read_text();s=s[s.index('def run(fullpage=False):'):s.index("if __name__=='__main__':")]
 i=s.index("        src=d/'src';");j=s.index('        ko=g.build(src,k);',i);s=s[:i]+"        src=d/'src';bank.setup(src)\n"+s[j:]
 # Every mode uses one binary; only policy differs. Keep original generator
 # driver labels for its parse, then name them by the actual treatment.
 s=rep(s,"out.append(rec);print('PACK_ROW',json.dumps(rec),flush=True);", """out.append(rec)
                if which!='ntfs3':
                    wb=re.search(r'RNTFS_BUFFERED calls=64 bytes=1048576 wb_epochs=64 wb_members=64 wb_pages=256 errors=0',log);assert wb
                    assert nums['total_flushes']==(130 if which=='fullpage' else 256),nums
                reported={**rec,'driver':{'generic':'inline','fullpage':'pipeline','ntfs3':'ntfs3'}[which]}
                print('BANK_SINGLE_ROW',json.dumps(reported),flush=True);""")
 scope={**vars(base),'app':app,'bank':bank};exec(s,scope);scope['run'](True)
if __name__=='__main__':run()
