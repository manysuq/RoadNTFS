#!/usr/bin/env python3
"""Positive match: native mtime and ctime for ordinary preallocated DATA."""
import time_gate as gate
# Validate two actual immutable captures and final native on-disk times.
gate.observe.run(prepare=gate.gen,install=gate.instrument,expect_both=True)
