  if(mode==3 || mode==7){
    int e=mode==3?1:2;check(pwrite(w,expected[e],N,0)==N&&!fsync(w),"ownership exchange");same(r,e,buf);
  }else if(mode==4 || mode==5 || mode==6){
    /* Both comparison cases ask for the same final fsync and write identical
     * contiguous bytes through an already-open FD. Mode 6 covers all sizes,
     * EOF and subsequent short reuse of the bank formerly holding 4 pages. */
    unsigned ns[]={4,2,3,1}, starts[]={123,0,N/4096-3,4095};
    unsigned batches=mode==6?4:1;
    unsigned long long before=written_sectors();
    for(unsigned b=0;b<batches;b++){
      unsigned char data[4*4096];
      for(unsigned j=0;j<ns[b]*4096;j++)data[j]=(unsigned char)(17+29*j+31*(j/4096)+7*b);
      size_t bytes=ns[b]*4096;off_t off=starts[b]*4096ULL;
      if(mode==5)for(unsigned j=0;j<ns[b];j++)check(pwrite(w,data+j*4096,4096,off+j*4096)==4096,"independent page pwrite");
      else check(pwrite(w,data,bytes,off)==(ssize_t)bytes,"range pwrite");
      memcpy(expected[1]+off,data,bytes);
      if(mode==6){check(!fsync(w),"range fsync");same(r,1,buf);}
    }
    check(!fsync(w),"final requested fsync");
    unsigned long long after=written_sectors();check(after>=before,"monotone accounting");
    same(r,2,buf);check(!posix_fadvise(r,0,0,POSIX_FADV_DONTNEED),"evict clean file folios");same(r,2,buf);
    printf("RANGE_DISKSTATS mode=%d sectors=%llu\n",mode,after-before);
  }else check(0,"unexpected mode");
  close(r);close(w);free(buf);check(!umount("/mnt"),"clean umount");stop(1);
}
