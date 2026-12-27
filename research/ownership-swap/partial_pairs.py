#!/usr/bin/env python3
"""Feasibility of paired ownership changes for cluster-aligned partial writes.
Only creates its own regular NTFS fixture. NOT a journal/kernel implementation.
The caller supplies the decision in this experiment; see on_image_decision.py
for a separately qualified whole-file decision codec. Timings are NOT measured.
"""
from pathlib import Path
import tempfile,random,struct,os,json
import ownership_swap_fixture as nt
from on_image_decision import D,SECTOR,Media,create

class DoesNotFit(Exception): pass
def new_record(prior,runs,expected_clusters,*,logical_bytes=None):
    """Resize the *last*, plain, unnamed DATA mapping array within this FILE
    record's existing space. No new attribute slots, extension records or MFT allocation.
    Enforces canonical run length/delta width and exact same total size."""
    b=nt.rec_decode(prior,SECTOR);p,n,off,_=nt.data(b);used=nt.get(b,24,'I');allocated=nt.get(b,28,'I')
    nt.ck(allocated==len(b) and p+n+4<=used<=p+n+8 and nt.get(b,p+n,'I')==0xffffffff,'DATA not last')
    logical=expected_clusters*D if logical_bytes is None else logical_bytes
    nt.ck((expected_clusters-1)*D<logical<=expected_clusters*D and nt.get(b,p+40,'Q')==expected_clusters*D and nt.get(b,p+48,'Q')==nt.get(b,p+56,'Q')==logical, 'incomplete initialized file')
    enc=bytearray();last=0;total=0
    for v,l,k in runs:
        nt.ck(v==total and k>0 and l>0,'run continuity')
        # A positive length whose high bit would be set needs a leading zero byte
        # for ntfs-3g interoperability (e.g. 200 => c8 00, not c8).
        ln=nt.minimal(k,True);dl=nt.minimal(l-last,True)
        enc+=bytes([len(ln)|(len(dl)<<4)])+ln+dl;last=l;total+=k
    nt.ck(total==expected_clusters,'run length');enc.append(0)
    attr=(off+len(enc)+7)//8*8;end_blob=bytes(b[p+n:used]);newused=p+attr+len(end_blob)
    if newused>allocated:raise DoesNotFit
    if newused>used and any(b[used:newused]):raise DoesNotFit # never consume unknown slack
    # Preserve all unrelated attributes/record bytes. We may consume zero
    # spare bytes after END or release bytes used by an earlier mapping tail.
    b[p+off:max(used,newused)]=bytes(max(used,newused)-p-off)
    b[p+off:p+off+len(enc)]=enc;b[p+attr:newused]=end_blob
    struct.pack_into('<I',b,p+4,attr);struct.pack_into('<I',b,24,newused)
    post=nt.rec_encode(b,SECTOR)
    nt.ck(nt.data(nt.rec_decode(post,SECTOR))[3]==runs,'encoding mismatch')
    return post
def planned(mask,ranges,invert=False):
    runs=[];s=0;cur=mask[0]^invert
    for j in range(1,len(mask)+1):
        if j==len(mask) or cur!=(mask[j]^invert):
            runs.append((s,ranges[int(cur)]+s,j-s))
            if j<len(mask):s=j;cur=mask[j]^invert
    return runs
def shape(records,mask,ranges):
    n=len(mask);r=[planned(mask,ranges,False),planned(mask,ranges,True)]
    # Independent extent ownership: each file receives one and only one of
    # the two preallocated candidates at every VCN; no alias or unowned pages.
    for j,k in enumerate(r):
        loc=[l+i for v,l,m in k for i in range(m)]
        nt.ck(len(set(loc))==n and set(loc)==set(ranges[int(bool(mask[i])^bool(j))]+i for i in range(n)),'coverage')
    return [new_record(old,k,n) for old,k in zip(records,r)],r
def profile(prior,ranges,n,work):
    mask=bytearray(n);accepted=0;last=0;peak=0;first=None
    for off,count in work:
        new=mask.copy()
        for i in range(off,off+count):new[i]^=1
        runs=[planned(new,ranges,k) for k in (0,1)]
        try:
            for i in range(2):new_record(prior[i],runs[i],n)
        except DoesNotFit:
            first={'request':accepted+1,'wanted_runs':len(runs[0]),'at_cluster':off};break
        mask=new;last=len(runs[0]);peak=max(peak,last);accepted+=1
    return {'accepted_before_first_fallback':accepted,'last_run_count':last,'peak_runs':peak,'first_refusal':first}
def main():
    n=4096;size=n*D;initial=random.Random(3102).randbytes(size)
    with tempfile.TemporaryDirectory(prefix='rntfs-partial-map-') as td:
        im,root=create(td,size,initial); cat=lambda x:nt.cli('ntfscat',str(im),'/'+x);bitmap=cat('$Bitmap')
        old=bytearray(initial);reserved=bytearray(cat('lab-reserved.bin'));mask=bytearray(n)
        touched=0;proofs=0;overlap=0;native=0;drain=0
        with Media(im,root) as d:
            # This independent partial-layout experiment uses an immutable
            # external decision for each step, NOT the whole-file control protocol.
            ranges=tuple(l//D for l in root.ranges);base=d.home()
            starts=[(200,32),(640,24),(208,8),(1200,1),(190,70),(4095,1)]
            for epoch,(o,k) in enumerate(starts,1):
                previous=d.home(); newmask=mask.copy()
                for v in range(o,o+k):newmask[v]^=1
                post,runs=shape(previous,newmask,ranges);patch=random.Random(1113+epoch).randbytes(k*D)
                # Full preflight succeeds BEFORE scratch writes; a refused request
                # can drop to the ordinary fixed-home path without changing scratch.
                for j,v in enumerate(range(o,o+k)):
                    p=(ranges[1-mask[v]]+v)*D
                    d.wr(p,patch[j*D:(j+1)*D])
                    if mask[v]:overlap+=1
                d.fence()
                nt.ck(cat('stream.bin')==old,'premature visibility')
                reserved[o*D:(o+k)*D]=old[o*D:(o+k)*D];old[o*D:(o+k)*D]=patch;touched+=k*D
                for cut in nt.powerset(4):
                    for loc,pre in zip(root.positions,previous):d.wr(loc,pre)
                    for bit in cut:
                        ix,j=divmod(bit,2);d.wr(root.positions[ix]+j*SECTOR,post[ix][j*SECTOR:(j+1)*SECTOR])
                    for loc,known in zip(root.positions,post):d.wr(loc,known)
                    d.fence()
                    for label,goal in [('stream.bin',old),('lab-reserved.bin',reserved),('$Bitmap',bitmap)]:
                        got=cat(label)
                        if got!=goal:
                            ix=next((i for i,(l,r) in enumerate(zip(got,goal)) if l!=r),min(len(got),len(goal)))
                            raise AssertionError((epoch,o,k,cut,label,ix,len(got),len(goal)))
                    proofs+=1;native+=2
                drain+=sum(map(len,post));mask=newmask
            rng=random.Random(111776)
            workloads={'sequential_128KiB':[(i,32) for i in range(0,n,32)],
                       'random_4KiB':[(rng.randrange(n),1) for i in range(500)],
                       'hotspot_4KiB':[(rng.randrange(32),1) for i in range(500)],
                       'strided_4KiB':[(2*i,1) for i in range(1000)]}
            bounds={name:profile(base,ranges,n,work) for name,work in workloads.items()}
        print(json.dumps({'scope':'actual NTFS partial-run layout; trusted decision, not a crash-safe partial writer','new_payload_bytes_written':touched,'full_file_bytes_per_target':size,'touched_clusters_already_swapped':overlap,'MFT_bytes_per_normal_drain_sum':drain,'sector_subset_replays':proofs,'native_file_byte_comparisons':native,'allocation_bitmap_unchanged':True,'layout_only_fragmentation_profiles':bounds},indent=2))
if __name__=='__main__':main()
