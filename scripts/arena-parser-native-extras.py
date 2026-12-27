#!/usr/bin/env python3
"""Exercise the two native-image-gated Rust tests against the regenerated suite.
No external image and no host mounting; copies of a private native regular fixture only."""
import argparse,importlib.util,os,pathlib,shlex,tempfile
import run as vm
def load(name):
 sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
p=argparse.ArgumentParser();p.add_argument('suite_dir',type=pathlib.Path);a=p.parse_args()
assert __debug__ and os.geteuid()!=0
suite=a.suite_dir.resolve();assert suite.parent==vm.TMP.resolve() and suite.name.startswith('cloud-parser-')
exe=vm.regular(suite/'parser-test');src=vm.regular(suite/'images/complex.img');seed=vm.sha(src)
with tempfile.TemporaryDirectory(prefix='dos-lookup-',dir=vm.TMP) as path:
 d=pathlib.Path(path);dl=load('dirlist-test');ig=load('index-geometry-test')
 flags=os.environ.get('RNTFS_NTFS3G_CC_FLAGS')
 if flags is None:flags=vm.run('pkg-config','--cflags','--libs','libntfs-3g',text=True,capture_output=True).stdout
 dos=vm.clone(src,d/'volume.img');helper=d/'dos-alias'
 vm.run('cc','-O2',vm.ROOT/'scripts/fixtures-src/dos-alias.c',*shlex.split(flags),'-o',helper);vm.run(helper,dos,'wide')
 for j in (0,90,179):assert vm.run('ntfscat',dos,f'/wide/E{j:03d}~1.TXT',capture_output=True).stdout==f'Indexed directory record {j:03d}\n'.encode()
 doslist=d/'listed-dos.img';dl.build(dos,doslist,'good')
 test_env=dict(os.environ,RUST_MIN_STACK='16777216',RNTFS_DOS_TEST_IMAGE=str(dos),RNTFS_DOS_LISTED_IMAGE=str(doslist))
 vm.run(exe,'--ignored','--exact','tests::native_dos_alias_cache_fixture',cwd=suite,env=test_env)
 idx16=d/'index-16384.img';idx64=d/'index-65536.img';idxlist=d/'listed-index-16k.img'
 ig.repack(src,idx16,16384,False);ig.repack(src,idx64,65536,False);dl.build(idx16,idxlist,'good')
 for image in (idx64,idxlist):
  names=vm.run('ntfsls','-p','/wide',image,capture_output=True,text=True).stdout.splitlines()
  assert sorted(n for n in names if n not in ('.','..'))==[f'entry-{i:03d}-long-name.txt' for i in range(180)]
 test_env.update(RNTFS_WIDE_INDEX_TEST_IMAGE=str(idx64),RNTFS_WIDE_INDEX_LISTED_IMAGE=str(idxlist))
 vm.run(exe,'--ignored','--exact','tests::native_wide_index_retry_is_pre_emission',cwd=suite,env=test_env)
assert vm.sha(src)==seed
print('ARENA_TWO_NATIVE_FIXTURE_GATES_PASS; private source unchanged')
