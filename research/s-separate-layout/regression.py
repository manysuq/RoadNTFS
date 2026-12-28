#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain the complete prior S-only logical EOF/large native window layout."""
from pathlib import Path
import layout as gate
import stamped_positive,tail_exact
from two_mounts import cc
def atomic_cc(t,n,src):
    helper=r'''#include <stdarg.h>
static void report(const char *fmt,...){
 char b[160]="<6>";va_list ap;va_start(ap,fmt);int n=vsnprintf(b+3,sizeof(b)-3,fmt,ap);va_end(ap);
 int fd=open("/dev/kmsg",O_WRONLY);ck(fd>=0&&n>0&&n<(int)sizeof(b)-3&&write(fd,b,n+3)==n+3&&!close(fd),"witness");
}
'''
    src=src.replace('printf("EOF_MARK','report("EOF_MARK').replace('printf("CONTENT_MARK','report("CONTENT_MARK')
    src=src.replace('printf("EOF_ACK %u\\n",g);','').replace('printf("FW_ACK %u\\n",g+1);','')
    assert src.count('int main(void)')==1
    return cc(t,n,src.replace('int main(void)',helper+'int main(void)'))
stamped_positive.cc=tail_exact.cc=atomic_cc
class SOnly:
    prep=staticmethod(gate.prep)
    @staticmethod
    def wire(cookie,kind,serial,epoch,*a,**kw):
        if kind==0:
            return gate.wire(cookie,kind,serial,epoch,*a,layout=epoch,prior_layout=max(0,epoch-1),base_layout=kw.get('base_epoch',0),**kw)
        return gate.wire(cookie,kind,serial,epoch,*a,layout=epoch,**kw)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--s-module',type=Path,required=True)
    a=p.parse_args()
    opts='typed_delay_ms=60000 s_window_pages=2048 extent_submit=1 borrow_folios=1 joint_policy=0 joint_fixed_pages=4'
    stamped_positive.run(SOnly,module=a.s_module,opts=opts)
    tail_exact.run(SOnly,module=a.s_module,opts=opts,wide=True,eof_refusal=True)
