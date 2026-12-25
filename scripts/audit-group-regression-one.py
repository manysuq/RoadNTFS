#!/usr/bin/env python3
"""Run only the existing named disposable QEMU regressions, with disk guard
and the exact preboot-only retry already used by the batch phase suite.
"""
import importlib.util, pathlib, runpy, shutil, sys
import run as vm
ALLOWED={'allocation-test.py','ownership-test.py','unlink-many-test.py','index-nr-unlink-test.py'}
if len(sys.argv)<2 or sys.argv[1] not in ALLOWED:raise RuntimeError('Only explicit known synthetic regressions')
script=pathlib.Path(__file__).with_name(sys.argv[1]);spec=importlib.util.spec_from_file_location('batch_phase_retry',pathlib.Path(__file__).with_name('batch-phase-test.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);retry=vm.qemu

def guarded(*args,**kwargs):
 if shutil.disk_usage(vm.TMP).free<4*1024**3:raise RuntimeError('Disk guard: less than 4 GiB free')
 return retry(*args,**kwargs)
vm.qemu=guarded
sys.argv=[str(script),*sys.argv[2:]];runpy.run_path(str(script),run_name='__main__')
