#!/usr/bin/env python3
"""Same binary and same large-reserve image, only the maximum per-D span varies."""
import sys
import config as cfg
import wide
if __name__=='__main__':wide.test(int(sys.argv[1]),sys.argv[2],int(sys.argv[3]),cfg,c=int(sys.argv[4]))
