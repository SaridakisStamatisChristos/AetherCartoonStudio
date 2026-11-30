"""Windows compatibility shim for character-skill-build tooling (loaded via PYTHONPATH).

On Windows, select.select() only accepts sockets. tools/chrome_run.py waits on Chrome's
stderr pipe with select(); this shim lets select() also poll anonymous pipes by using
PeekNamedPipe, so the upstream fork can run unmodified. No-op on other platforms.
"""
import sys

if sys.platform == "win32":
    import ctypes
    import msvcrt
    import select as _select
    import socket as _socket
    import time as _time
    from ctypes import wintypes as _wt

    _orig_select = _select.select
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _peek = _kernel32.PeekNamedPipe
    _peek.argtypes = [_wt.HANDLE, ctypes.c_void_p, _wt.DWORD, ctypes.c_void_p, ctypes.POINTER(_wt.DWORD), ctypes.c_void_p]
    _peek.restype = _wt.BOOL

    def _fileno(obj):
        return obj if isinstance(obj, int) else obj.fileno()

    def _pipe_ready(obj):
        try:
            handle = msvcrt.get_osfhandle(_fileno(obj))
        except OSError:
            return True  # closed fd: let the subsequent read report EOF/error
        avail = _wt.DWORD(0)
        if not _peek(handle, None, 0, None, ctypes.byref(avail), None):
            return True  # broken pipe = EOF; os.read() will return b''
        return avail.value > 0

    def _is_socket(obj):
        if isinstance(obj, _socket.socket):
            return True
        try:
            msvcrt.get_osfhandle(_fileno(obj))
            return False
        except OSError:
            return True  # not a CRT fd -> assume a socket handle

    def select(rlist, wlist, xlist, timeout=None):
        if wlist or xlist or all(_is_socket(o) for o in rlist):
            return _orig_select(rlist, wlist, xlist, timeout)
        deadline = None if timeout is None else _time.monotonic() + timeout
        while True:
            ready = [o for o in rlist if not _is_socket(o) and _pipe_ready(o)]
            socks = [o for o in rlist if _is_socket(o)]
            if socks:
                ready += _orig_select(socks, [], [], 0)[0]
            if ready:
                return ready, [], []
            if deadline is not None and _time.monotonic() >= deadline:
                return [], [], []
            _time.sleep(0.02)

    _select.select = select

    # subprocess: tools call ['npx', ...] / ['sh', ...]; CreateProcess only appends .exe, so npx.cmd is
    # never found. Resolve a bare program name through PATHEXT (shutil.which) when shell=False.
    import os as _os
    import shutil as _shutil
    import subprocess as _subprocess

    _orig_init = _subprocess.Popen.__init__
    _BROWSERS = ("chrome.exe", "msedge.exe", "chromium.exe", "chrome-headless-shell.exe")
    # Browsers launched by the upstream Python tooling (tools/chrome_run.py) only load 127.0.0.1 pages. Measured: a bare
    # headless Chrome opens ~10 external connections in 25 s (Google services, LAN Chromecast discovery); with
    # _QUIET_FLAGS it opens none. AETHER_OFFLINE=1 adds a dead proxy as well (loopback stays direct).
    _QUIET_FLAGS = ["--disable-background-networking", "--disable-component-update", "--disable-domain-reliability", "--disable-sync",
                    "--no-pings", "--disable-features=OptimizationHints,MediaRouter,Translate,AutofillServerCommunication"]
    _OFFLINE_FLAGS = ["--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=127.0.0.1;localhost;[::1]"]

    # Rhubarb Lip Sync 1.14.0 for Windows is not long-path aware: an input path of >= 260 characters fails with "Could
    # not open sound file" (an extended-length \\?\ prefix is rejected too). NEW-A5-01. tools/cues.py passes the WAV inside the
    # compile output folder, which under deep build roots is longer than that. Such a file argument is replaced by a
    # short temporary copy (removed when the calling process exits); Rhubarb's JSON does not carry the path onward
    # (cues.py writes its own metadata). Shorter paths are passed unchanged.
    _RHUBARB_LONG = 240
    _rhubarb_tmp = []

    def _rhubarb_short_args(args):
        import atexit
        import tempfile

        out = list(args)
        for i, arg in enumerate(out[1:], 1):
            if not isinstance(arg, str) or len(arg) < _RHUBARB_LONG or arg.startswith("-") or not _os.path.isfile(arg):
                continue
            if not _rhubarb_tmp:
                _rhubarb_tmp.append(tempfile.mkdtemp(prefix="aer-"))
                atexit.register(_shutil.rmtree, _rhubarb_tmp[0], True)
            short = _os.path.join(_rhubarb_tmp[0], f"{i}{_os.path.splitext(arg)[1]}")
            _shutil.copyfile(arg, short)
            out[i] = short
        return out

    def _popen_init(self, args, *a, **kw):
        if not kw.get("shell") and isinstance(args, (list, tuple)) and args and isinstance(args[0], str):
            prog = args[0]
            if not _os.path.dirname(prog) and not _os.path.splitext(prog)[1]:
                env = kw.get("env")
                found = _shutil.which(prog, path=(env or _os.environ).get("PATH"))
                if found:
                    args = [found, *args[1:]]
            if _os.path.basename(args[0]).lower() == "rhubarb.exe":
                args = _rhubarb_short_args(args)
            if _os.path.basename(args[0]).lower() in _BROWSERS:
                extra = _QUIET_FLAGS + (_OFFLINE_FLAGS if _os.environ.get("AETHER_OFFLINE") == "1" else [])
                args = [args[0], *extra, *args[1:]]
        return _orig_init(self, args, *a, **kw)

    _subprocess.Popen.__init__ = _popen_init
