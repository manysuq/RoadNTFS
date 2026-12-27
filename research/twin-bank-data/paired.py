#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import sys,os,subprocess as sp,statistics,struct
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'multifile-cohort'))
import ordinary as base
from instrument import rep
import bank
def app(d,overlap):
 code=(D.parent/'ownership-range/range_bench_init.c').read_text().split('int main(void)')[0]+(D.parent/'multifile-cohort/guest.c').read_text().replace('GEN_FLAGS',base.base.FLAGS)
 code=rep(code,'co?"cohort_ms=3":"cohort_ms=0"', 'access("/pipeline",F_OK)==0?"cohort_ms=3 wal_pipeline=1":co?"cohort_ms=3 wal_pipeline=0":"cohort_ms=0 wal_pipeline=0"')
 if overlap:code=rep(code,'43+4*(e%17)','43+2*(e%3)')
 c=d/'init.c';exe=d/'app';c.write_text(code);sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-misleading-indentation',c,'-o',exe],check=True);return exe.read_bytes()
def represent_closed(arena,expected_epochs,pipeline):
 # Positive disk witness on the two ordinary completed markers, including records
 # addressed through the correct bank and the bytes named by the last decisions.
 B=4096;assert len(arena)==4116*B
 slot=lambda pg:struct.unpack_from('<Q',pg,64)[0]
 def crc32c(data):
  c=0xffffffff
  for x in data:
   c^=x
   for _ in range(8):c=(c>>1)^(0x82f63b78 if c&1 else 0)
  return c^0xffffffff
 sels=sorted([(slot(arena[i*B:(i+1)*B]),i,arena[i*B:(i+1)*B])for i in [0,1]])
 last=2+expected_epochs+(1 if pipeline else expected_epochs)
 assert [z[0]for z in sels]==[last-1,last]
 for gen,i,p in sels:
  assert p[:8]==b'RNTFDB03' and (gen-1)%2==i and struct.unpack_from('<I',p,8)[0]==3
  assert crc32c(p[:-4])==struct.unpack_from('<I',p,B-4)[0]
  m,d,h,seal=struct.unpack_from('<IIII',p,72)
  if gen==last:assert (m,d,h,seal)==(0,0,0,0);continue
  assert m in (1,2) and d==m*4 and h==1
  ho=(2+i*2057)*B;head=arena[ho:ho+B];assert head[:8]==b'RNTFDH03' and slot(head)==gen and crc32c(head)==seal
  assert struct.unpack_from('<III',head,72)==(m,d,h)
  owners=[];pos=128+m*40;data=ho+9*B
  for j in range(m):
   owner,seq,off,sz,count=struct.unpack_from('<QQQQI',head,128+j*40);assert owner>=16 and seq>0 and off%4096==0 and sz==16384 and count==4;owners.append(owner)
   for k in range(count):
    home,checksum=struct.unpack_from('<QI',head,pos);assert home%4096==0 and crc32c(arena[data:data+B])==checksum
    pos+=16;data+=B
  assert owners==sorted(set(owners))
def run(bench,overlap):
 base.app=lambda d:app(d,overlap);base.inst.setup=bank.setup
 s=(D.parent/'multifile-cohort/ordinary.py').read_text();s=s[s.index('def run(bench):'):s.index("if __name__=='__main__':")]
 s=rep(s,"modes=['separate','cohort','ntfs3']","modes=['cohort','pipeline','ntfs3']")
 s=rep(s,"if which in ('prepare','cohort')","if which in ('prepare','cohort','pipeline')")
 s=rep(s,"else ['cohort']","else ['pipeline']")
 s=rep(s,"if m=='cohort':assert", "if m in ('pipeline','cohort'):assert")
 s=rep(s,"                row=dict(trial=",'''                    represent_closed(disk[joff:joff+jlen],int(wb[1]),m=='pipeline')
                    assert int(a['fl'])== (2*int(wb[1])+2 if m=='pipeline' else 4*int(wb[1])),(wb[1],a['fl'])
                row=dict(trial=''')
 s=rep(s,"['separate','ntfs3'] if bench", "['cohort','ntfs3'] if bench")
 s=rep(s,"z['mode']=='cohort' and z['trial']", "z['mode']=='pipeline' and z['trial']")
 if overlap:s=rep(s,'(43+4*(e%17))*B','(43+2*(e%3))*B')
 scope={**vars(base),'represent_closed':represent_closed};exec(s,scope);scope['run'](bench)
if __name__=='__main__':run('--bench' in sys.argv,'--overlap' in sys.argv)
