#!/usr/bin/env python3
"""Fresh native regular synthetic anchor/stream; no host device or mount."""
import hashlib,importlib.util,json,os,pathlib,re,tempfile
import run as vm
def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
stream=load('packed-buffered-stream');m2=stream.m2;frag=stream.frag;B=4096;MAX=4096;J=(4118 if os.environ.get("RNTFS_ARENA_MIRROR")=="1" else 4116)*B;SIZE=MAX*B;TAIL=255123
def owner(path,name,size):
 text=vm.run('ntfsinfo','-F','/'+name,path,capture_output=True,text=True).stdout
 num=int(re.search(r'Dumping Inode (\d+)',text)[1]);seq=int(re.search(r'MFT Record Seq\. Numb\.:\s*(\d+)',text)[1]);runs=m2.mapping(path,name);ds=[];off=0
 for v,l,n in runs:
  assert v==off and n>0 and l%B==0 and n%B==0;ds.extend(range(l,l+n,B));off+=n
 assert off==(size+B-1)//B*B and len(set(ds))==len(ds) and num>=16 and seq>0
 return num,seq,tuple(ds),runs
def tail_bytes():return bytes((i*37+(i>>9)+13)%251 for i in range(TAIL))
def main():
 assert os.geteuid()!=0;os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);frag.guard()
 root=pathlib.Path(tempfile.mkdtemp(prefix='arena-native-seed-',dir=vm.TMP));img=root/'volume.img';vm.format_image(img,128*1024*1024)
 zero=root/'arena-zero.bin';vm.exclusive(zero,size=J);assert vm.regular(img)==img;vm.run('ntfscp','-f',img,vm.regular(zero),'/'+m2.JNAME)
 blob=root/'stream-source.bin';vm.exclusive(blob,data=stream.original());vm.run('ntfscp','-f',img,vm.regular(blob),'/stream.bin')
 t=root/'tail-source.bin';vm.exclusive(t,data=tail_bytes());vm.run('ntfscp','-f',img,vm.regular(t),'/tail.bin')
 jr=m2.mapping(img,m2.JNAME);base=jr[0][1];assert jr==[(0,base,J)],jr
 o=owner(img,'stream.bin',SIZE);q=owner(img,'tail.bin',TAIL);assert len(o[3])==1,o[3]
 anchor=set(range(base,base+J,B));assert anchor.isdisjoint(o[2]) and anchor.isdisjoint(q[2]) and set(o[2]).isdisjoint(q[2])
 # An explicit nonzero *physical* EOF slack sentinel inside the last
 # already allocated ordinary DATA block of this fresh regular image.
 # Native logical length/mapping and bytes are untouched.
 slack=bytes((17+i*3)%251+1 for i in range(B-TAIL%B));off=q[2][-1]+TAIL%B
 assert vm.regular(img)==img
 with img.open('r+b') as f:f.seek(off);f.write(slack);f.flush();os.fsync(f.fileno())
 raw=img.read_bytes();assert not any(raw[base:base+J]);assert stream.a.raw_data(raw,o)==stream.original()
 assert b''.join(raw[p:p+B] for p in q[2])[:TAIL]==tail_bytes()
 assert raw[off:off+len(slack)]==slack
 assert vm.run('ntfscat',img,'/stream.bin',capture_output=True).stdout==stream.original()
 assert vm.run('ntfscat',img,'/tail.bin',capture_output=True).stdout==tail_bytes()
 identity={'seed_sha':vm.sha(img),'layout':'one contiguous run, 128MiB native synthetic','anchor_base':base,'anchor_bytes':J,'stream_owner':o[0],'stream_sequence':o[1],'stream_runs':o[3],'tail_owner':q[0],'tail_seq':q[1],'tail_runs':q[3],'tail_slack_bytes':len(slack),'stream_logical_sha':hashlib.sha256(stream.original()).hexdigest()}
 vm.exclusive(root/'identity.json',data=(json.dumps(identity,indent=2)+'\n').encode());print('ARENA_SEED',img,'IDENTITY',identity,flush=True)
if __name__=='__main__':main()
