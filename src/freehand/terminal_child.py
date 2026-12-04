"""Acquire the PTY in a fresh interpreter, not a preexec_fn inside the threaded web server."""
from __future__ import annotations

import os
import sys


def main() -> None:
    if os.name == "nt":
        import signal
        import subprocess
        # CreateProcess can copy the daemon's redirected standard handles even into a new pseudoconsole.
        with open("CONIN$", "rb", buffering=0) as source, open("CONOUT$", "wb", buffering=0) as sink:
            child = subprocess.Popen([sys.argv[-1], "-NoLogo", "-NoProfile"], stdin=source, stdout=sink, stderr=sink)
            signal.signal(signal.SIGINT, lambda *_: None)  # let the shell handle Ctrl+C, not this waiter
            raise SystemExit(child.wait())
    import fcntl
    import termios
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    shell = sys.argv[-1]
    os.execv(shell, [shell, "-i"])


if __name__ == "__main__":
    main()
