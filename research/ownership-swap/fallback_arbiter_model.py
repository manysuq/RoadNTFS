#!/usr/bin/env python3
"""Protocol-ordering model only. Fixed-home redo with a logical-to-physical
binding versus metadata redo with canonical physical owner exchange. Sector
checks/EIO and logs/selector replicas are abstracted by per-protocol gates.
Two two-page DATA extents, one writer, no external/native mount, clean
independent anchors and monotonically durable clean layout epoch assumed.
"""
from dataclasses import dataclass,replace as R
from itertools import product
@dataclass(frozen=True)
class Media:
 data:tuple=((0,1),(90,91))
 maps:tuple=(0,1)
 epoch:int=0
 fixed:tuple=() # ACTIVE epoch, physical extent, page, value
 swap:tuple=()  # ACTIVE previous epoch, old physical target, new target, value
class Refuse(Exception):pass
def ck(ok):
 if not ok: raise Refuse()
def layout(m):
 ck(not m.swap and m.maps in ((0,1),(1,0)) and m.maps[0]==m.epoch%2)
 return m.maps[0]
def page(m,x,i,val):
 q=list(map(list,m.data));q[x][i]=val;return R(m,data=tuple(map(tuple,q)))
def recover(m):
 # Authenticate BOTH independent decisions before *either* may write.
 ck(not(m.fixed and m.swap))
 if m.fixed:
  e,x,i,val=m.fixed;ck(layout(m)==x and m.epoch==e and i in (0,1))
  m=page(m,x,i,val);yield m
  m=R(m,fixed=());yield m
 elif m.swap:
  e,x,y,vals=m.swap;ck(x==e%2 and y==1-x and m.data[y]==vals)
  ck((m.epoch==e and m.maps in ((x,y),(y,y),(y,x))) or (m.epoch==e+1 and m.maps==(y,x)))
  m=R(m,maps=(y,m.maps[1]));yield m
  m=R(m,maps=(y,x));yield m
  m=R(m,epoch=e+1);yield m
  m=R(m,swap=());yield m
 else:layout(m)
 yield m
def op(m,kind,num):
 # Conservative first integration: fully drain under one owner, replan from
 # logical offsets; no stale physical plans or dirty-on-old-map survivors.
 m=list(recover(m))[-1];x=layout(m)
 if kind=='F':
  i=num%2;m=R(m,fixed=(m.epoch,x,i,num+20));yield m,True
 else:
  y=1-x;vals=(num+30,num+40)
  for i,v in enumerate(vals):
   m=page(m,y,i,v);yield m,False
  m=R(m,swap=(m.epoch,x,y,vals));yield m,True
 for z in recover(m):yield z,True
def logical(m):return m.data[layout(m)]
def denied(m):
 g=recover(m)
 try:next(g);raise AssertionError('mutated invalid combined evidence')
 except Refuse:pass
def main():
 checkpoints=recuts=handoffs=0
 for kinds in product('FS',repeat=4):
  m=Media()
  for i,k in enumerate(kinds,1):
   old=logical(m);states=list(op(m,k,i));final=states[-1][0];want=logical(final)
   for torn,committed in states:
    for second_cut in recover(torn):
     healed=list(recover(second_cut))[-1]
     assert logical(healed)==(want if committed else old) and not healed.fixed and not healed.swap
     # Admitting the opposite protocol during interrupted recovery must
     # first reach clean using the selected owner's original instructions.
     other='F' if k=='S' else 'S'
     signed=states[-1][0] if committed else m
     expect=logical(list(op(signed,other,9))[-1][0])
     actual=list(op(second_cut,other,9))[-1][0]
     assert logical(actual)==expect;handoffs+=1;recuts+=1
    checkpoints+=1
   m=final
 af=next(op(Media(),'F',1))[0];ass=list(op(Media(),'S',1))[2][0]
 for bad in [R(af,swap=ass.swap),R(af,epoch=1,maps=(1,0)),R(af,fixed=(0,1,1,85)),R(ass,data=((0,1),(63,41))),R(ass,epoch=1)]:
  denied(bad)
 # Negative control: old physical plan now refers to the previous (private)
 # data. Executing it can silently corrupt scratch while user bytes stay stale.
 m=list(op(Media(),'S',5))[-1][0];broken=page(m,0,1,123)
 assert logical(broken)==logical(m) and broken.data[broken.maps[1]]!=m.data[m.maps[1]]
 print(f'ARB_MODEL histories=16 persistent_checkpoints={checkpoints} interrupted_replays={recuts} opposite_admissions={handoffs} conflicts_refused_before_write=5 stale_map_negative=1')
if __name__=='__main__':main()
