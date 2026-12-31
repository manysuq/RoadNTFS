#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate contextual new Linux ntfs comparator, same native read workload."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-read-window'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='f3ae207cebe9822b64c77b23091ebdba1c0cf4dd7645f0011b75dd4950b20673'
edit=r'''
csub("if(stock){module(\"/nls_utf8.ko\",\"\");module(\"/ntfs3.ko\",\"\");}",
     "int new_ntfs=access(\"/ntfs.ko\",F_OK)==0; if(stock){module(\"/nls_utf8.ko\",\"\");module(new_ntfs?\"/ntfs.ko\":\"/ntfs3.ko\",\"\");}")
csub('stock?"ntfs3":"rntfsstdlab"','stock?(new_ntfs?"ntfs":"ntfs3"):"rntfsstdlab"')
sub("with tempfile.TemporaryDirectory(prefix='rntfs-read-equal-')as tmp:",
    "new_native_modules=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs/ntfs.ko.zst')]\nwith tempfile.TemporaryDirectory(prefix='rntfs-read-equal-')as tmp:")
sub("order=list(a.mode)+['ntfs3'];","order=['w128','ntfs3','ntfs'];")
sub("entries+=native_modules if mode=='ntfs3'else","entries+=new_native_modules if mode=='ntfs'else native_modules if mode=='ntfs3'else")
sub("ko if mode!='ntfs3'else native_modules[-1][2]",
    "new_native_modules[-1][2] if mode=='ntfs'else native_modules[-1][2] if mode=='ntfs3'else ko")
assert t.count("mode!='ntfs3'")>=3
t=t.replace("mode!='ntfs3'","mode not in ('ntfs3','ntfs')")
sub("'READ_WINDOW_ROW '","'NATIVE_CONTEXT_READ_ROW '")
sub("'READ_WINDOW_PASS'","'NATIVE_CONTEXT_READ_PASS'")
'''
anchor="exec(compile(t,str(p),'exec'),globals())"
text=raw.decode()
assert text.count(anchor)==1
exec(compile(text.replace(anchor,edit+"\n"+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
