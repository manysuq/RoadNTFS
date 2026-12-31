#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate newer native ntfs comparator, identical ordinary 16MiB workload."""
import hashlib
from pathlib import Path
H=Path(__file__).resolve().parent
outer=H.parent/'standard-direct-folio'/'compare.py'
raw=outer.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='2acdd9524f68b9839de32ef6714512a58259f889e1766e009c5cf328f1469a32'
extra=r"""
sub("order=[*binaries,'ntfs3'];","order=['direct','ntfs3','ntfs'];")
sub("    with tempfile.TemporaryDirectory(prefix='rntfs-fast-clean-')as tmp:",
    "    newer_modules=[(Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs/ntfs.ko.zst')]\n    with tempfile.TemporaryDirectory(prefix='rntfs-fast-clean-')as tmp:")
sub("        prefix,source=attach(",
    '''        sub('int stock=access("/nls_utf8.ko",F_OK)==0;', 'int stock=access("/nls_utf8.ko",F_OK)==0,new_ntfs=access("/ntfs.ko",F_OK)==0;')
        sub('module("/ntfs3.ko","");','module(new_ntfs?"/ntfs.ko":"/ntfs3.ko","");')
        sub('stock?"ntfs3":"rntfsstdlab"','stock?(new_ntfs?"ntfs":"ntfs3"):"rntfsstdlab"')
        prefix,source=attach(''')
sub("entries+=native_modules if mode=='ntfs3'else","entries+=newer_modules if mode=='ntfs'else native_modules if mode=='ntfs3'else")
sub("native_modules[-1][2] if mode=='ntfs3'else binaries[mode]",
    "newer_modules[-1][2] if mode=='ntfs'else native_modules[-1][2] if mode=='ntfs3'else binaries[mode]")
assert t.count("mode!='ntfs3'")>=4
t=t.replace("mode!='ntfs3'","mode not in ('ntfs3','ntfs')")
sub("'DIRECT_DATA_ROW '","'NATIVE_CONTEXT_WRITE_ROW '")
sub("'DIRECT_DATA_MATRIX_PASS rows='","'NATIVE_CONTEXT_WRITE_PASS rows='")
"""
text=raw.decode()
anchor="\n'''\n# Execute original exact wrapper"
assert text.count(anchor)==1
exec(compile(text.replace(anchor,"\n"+extra.replace("'''",'"""')+anchor),str(outer),'exec'),{'__file__':str(outer),'__name__':__name__})
