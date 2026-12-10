#!/usr/bin/env python3
"""Run ncspot (a terminal app) with no terminal, for a background service.

ncspot draws its screen to a pseudo-terminal that nobody reads, and is
controlled through its IPC socket instead. Usage: ncspot-pty.py [ncspot args]
"""
import fcntl
import os
import pty
import struct
import sys
import termios

BIN = os.environ.get("NCSPOT_BIN", os.path.expanduser("~/.local/bin/ncspot"))

pid, fd = pty.fork()
if pid == 0:
    os.environ.setdefault("TERM", "xterm-256color")
    os.execv(BIN, [BIN, *sys.argv[1:]])
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
try:
    while os.read(fd, 65536):  # discard the drawing
        pass
except OSError:
    pass
_, status = os.waitpid(pid, 0)
sys.exit(os.waitstatus_to_exitcode(status))
