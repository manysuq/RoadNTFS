#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Synthetic guest CPU-clock IP samples; exact signed symbol map, no host trace."""
import bisect,collections,hashlib,os,re,subprocess
from pathlib import Path
sha=lambda x:hashlib.sha256(x).hexdigest()
def parse_samples(log,module,road):
 cfg=re.findall(r'^PERF_CONFIG ([^\r\n]+)',log,re.M);maps=re.findall(r'^PERF_MAP ([^\r\n]+)',log,re.M);res=re.findall(r'^PERF_RESULT ([^\r\n]+)',log,re.M);samples=re.findall(r'^PERF_SAMPLES_BEGIN\r?\n(.*?)^PERF_SAMPLES_END\r?$',log,re.M|re.S);assert len(cfg)==len(maps)==len(res)==len(samples)==1
 print('PERF_RETAINED_BEGIN',flush=True);print('PERF_MAP '+maps[0]);print('PERF_CONFIG '+cfg[0]);print('PERF_SAMPLES_BEGIN\n'+samples[0]+'PERF_SAMPLES_END');print('PERF_RESULT '+res[0]);print('PERF_RETAINED_END',flush=True)
 cf={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',cfg[0])};r={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',res[0])};mp={k:int(v,16)for k,v in re.findall(r'(\w+)=([0-9a-f]{16})',maps[0])};ips=[int(v,16)for v in re.findall(r'^PERF_IP ([0-9a-f]{16})\r?$',samples[0],re.M)]
 assert cf['period_ns']==200000 and cf['kernel_only']==1 and 0<cf['ring_bytes']<=512*1024 and r['samples']==len(ips)>0 and r['lost_records']==r['throttle_records']==r['unknown_records']==r['bad_samples']==0 and 0<r['running_ns']<=r['enabled_ns']
 # Only signed guest kernel symbols. Exact KASLR anchor interval match
 # before any lookup; nearest preceding core text symbol, not inferred
 # instruction or source line. Unknown module symbols remain unlabeled.
 symfile=Path(os.environ['RK_SWAP_MODULES'])/'build'/'System.map';raw=symfile.read_bytes();assert sha(raw)=='d5c62b9bac84ddb60d8ca4429979c794efade7ce4393154c4c62cc114c52e0e7'
 syms=[];anchors={}
 for line in raw.decode().splitlines():
  a,t,n=line.split(None,2);addr=int(a,16)
  if n in ('_stext','_etext'):anchors[n]=addr
  if t in ('t','T'):syms.append((addr,n))
 st,et=anchors['_stext'],anchors['_etext'];delta=mp['st']-st;assert mp['et']==et+delta and mp['st']>0
 syms=sorted((x,n)for x,n in syms if st<=x<et);addresses=[x for x,_ in syms];ml=[];ma=[];md=0
 if road:
  assert mp['begin'] and mp['end'];text=subprocess.check_output(['objdump','-t',str(module)]).decode();symbols={}
  for l in text.splitlines():
   m=re.match(r'^([0-9a-f]+)\s+\S+\s+F\s+\.text\s+([0-9a-f]+)\s+(\S+)$',l)
   if m:
    x,size,n=m.groups();x=int(x,16);size=int(size,16)
    if size:ml.append((x,size,n));symbols[n]=x
  md=mp['begin']-symbols['slf_write_begin'];assert mp['end']==md+symbols['slf_write_end'];ml=sorted(ml);ma=[x for x,_,_ in ml]
 def sym(ip):
  if mp['st']<=ip<mp['et']:
   i=bisect.bisect_right(addresses,ip-delta)-1;assert i>=0;return syms[i][1]
  if road:
   x=ip-md;i=bisect.bisect_right(ma,x)-1
   if i>=0 and ml[i][0]<=x<ml[i][0]+ml[i][1]:return 'rust_ntfs::'+ml[i][2]
  return '<other-kernel-text>'
 counts=collections.Counter(map(sym,ips));cats=collections.Counter()
 def cat(n):
  if n.startswith('rust_ntfs::'):return 'road_module'
  if n=='<other-kernel-text>':return 'other_kernel_text'
  if any(k in n for k in ('clear_highpages','clear_page','kernel_init_pages','post_alloc_hook','prep_new_page')):return 'page_initialization'
  if any(k in n for k in ('copy_folio_from_iter','copy_from_iter','copy_page_from_iter','copy_from_user','copy_user','copy_folio_from_user','rep_movs')):return 'usercopy_symbol'
  if 'memcpy'in n or 'memmove'in n:return 'memory_copy_unspecified'
  if any(k in n for k in ('fault_in_','handle_mm_fault','do_user_addr_fault','exc_page_fault')):return 'fault_handler'
  if any(k in n for k in ('filemap_get','filemap_alloc','filemap_add','folio_alloc','alloc_pages','get_page_from_freelist')):return 'allocation_cache'
  if any(k in n for k in ('folio_mark_dirty','filemap_dirty','balance_dirty','mark_buffer_dirty','folio_account_dirtied')):return 'dirty_throttle'
  if any(k in n for k in ('perf_event','perf_swevent','perf_sample','hrtimer','sys_ioctl','vfs_ioctl')):return 'sampling_or_ioctl'
  if n.startswith('generic_perform_write')or n.startswith('iomap_'):return 'buffered_write_core'
  return 'other_core_symbol'
 for n,c in counts.items():cats[cat(n)]+=c
 assert sum(cats.values())==len(ips)
 return dict(module_sha256=sha(Path(module).read_bytes())if road else None,system_map_sha256=sha(raw),config=cf,result=r,categories=dict(cats),symbols=dict(counts.most_common()))
