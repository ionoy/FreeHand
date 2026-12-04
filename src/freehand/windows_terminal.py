"""Windows pseudoconsole for a person operating the workbench terminal. Requires Windows 10 1809+."""
from __future__ import annotations

import _winapi
import codecs
import contextlib
import ctypes as C
import msvcrt
import os
import queue
import shutil
import subprocess
import sys
import threading
from ctypes import wintypes as W
from pathlib import Path

from freehand.terminals import Terminal

kernel = C.WinDLL("kernel32", use_last_error=True)
ptr = C.c_void_p
size = C.c_size_t


def api(name, result, *args):
    fn = getattr(kernel, name)
    fn.restype, fn.argtypes = result, args
    return fn


# COORD is two shorts passed by value (columns in the low word).
create = api("CreatePseudoConsole", C.c_long, W.DWORD, W.HANDLE, W.HANDLE, W.DWORD, C.POINTER(W.HANDLE))
resize = api("ResizePseudoConsole", C.c_long, W.HANDLE, W.DWORD)
close = api("ClosePseudoConsole", None, W.HANDLE)
init_attrs = api("InitializeProcThreadAttributeList", W.BOOL, ptr, W.DWORD, W.DWORD, C.POINTER(size))
set_attr = api("UpdateProcThreadAttribute", W.BOOL, ptr, W.DWORD, size, ptr, size, ptr, ptr)
free_attrs = api("DeleteProcThreadAttributeList", None, ptr)


class Startup(C.Structure):
    _fields_ = [("cb", W.DWORD), ("reserved", ptr), ("desktop", ptr), ("title", ptr),
                ("coordinates_and_flags", W.DWORD * 8), ("show", W.WORD), ("reserved_size", W.WORD),
                ("reserved_data", ptr), ("stdin", W.HANDLE), ("stdout", W.HANDLE), ("stderr", W.HANDLE),
                ("attributes", ptr)]


class ProcessInfo(C.Structure):
    _fields_ = [("process", W.HANDLE), ("thread", W.HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]


spawn = api("CreateProcessW", W.BOOL, W.LPCWSTR, W.LPWSTR, ptr, ptr, W.BOOL, W.DWORD, ptr,
            W.LPCWSTR, C.POINTER(Startup), C.POINTER(ProcessInfo))


def launch(console: W.HANDLE, cwd: Path, shell: str) -> int:
    length = size()
    init_attrs(None, 1, 0, C.byref(length))
    attrs = C.create_string_buffer(length.value)
    if not init_attrs(attrs, 1, 0, C.byref(length)):
        raise C.WinError(C.get_last_error())
    try:
        if not set_attr(attrs, 0, 0x00020016, console, C.sizeof(W.HANDLE), None, None):  # PSEUDOCONSOLE
            raise C.WinError(C.get_last_error())
        startup = Startup(cb=C.sizeof(Startup), attributes=C.addressof(attrs))
        info = ProcessInfo()
        args = ([sys.executable, "__terminal__"] if getattr(sys, "frozen", False)
                else [sys.executable, "-m", "freehand.terminal_child"])
        command = C.create_unicode_buffer(subprocess.list2cmdline([*args, shell]))
        if not spawn(sys.executable, command, None, None, False, 0x00080000, None, str(cwd),
                     C.byref(startup), C.byref(info)):  # EXTENDED_STARTUPINFO_PRESENT
            raise C.WinError(C.get_last_error())
        _winapi.CloseHandle(info.thread)
        return info.process
    finally:
        free_attrs(attrs)


class WindowsTerminal(Terminal):
    def __init__(self, cwd: Path, owner: str) -> None:
        self._init_buffer(cwd, owner)
        shell = shutil.which("pwsh")
        if not shell:
            raise ValueError("Integrated terminals require PowerShell 7 (pwsh on PATH).")
        self.console_lock = threading.Lock()
        self.console = W.HANDLE()
        self.code: int | None = None
        self.done = threading.Event()
        self.inputs: queue.Queue[bytes] = queue.Queue(maxsize=16)
        with contextlib.ExitStack() as cleanup, contextlib.ExitStack() as console_ends:
            input_fd, self.writer = os.pipe()
            console_ends.callback(os.close, input_fd)
            cleanup.callback(os.close, self.writer)
            self.reader, output_fd = os.pipe()
            cleanup.callback(os.close, self.reader)
            console_ends.callback(os.close, output_fd)
            hr = create(30 << 16 | 100, msvcrt.get_osfhandle(input_fd), msvcrt.get_osfhandle(output_fd),
                        0, C.byref(self.console))
            if hr:
                raise OSError(f"Could not create Windows pseudoconsole: {hr:#x}")
            cleanup.callback(close, self.console)
            handle = launch(self.console, cwd, shell)
            cleanup.pop_all()
        threading.Thread(target=self._read_console, daemon=True).start()
        threading.Thread(target=self._write_console, daemon=True).start()
        threading.Thread(target=self._wait, args=(handle,), daemon=True).start()

    def _wait(self, handle: int) -> None:
        try:
            _winapi.WaitForSingleObject(handle, _winapi.INFINITE)
            self.code = _winapi.GetExitCodeProcess(handle)
        finally:
            _winapi.CloseHandle(handle)
            self._close_console()
            self.done.set()

    def _close_console(self) -> None:
        with self.console_lock:
            if self.console:
                close(self.console)
                self.console = W.HANDLE()

    def poll(self) -> int | None:
        return self.code

    def _read_console(self) -> None:
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        with os.fdopen(self.reader, "rb", buffering=0) as stream:
            while data := stream.read(16384):
                self._append(decoder.decode(data))

    def _write_console(self) -> None:
        # A shell that stops reading must not block an HTTP handler or accumulate unlimited pastes.
        try:
            with os.fdopen(self.writer, "wb", buffering=0) as stream:
                while not self.done.is_set():
                    try:
                        data = self.inputs.get(timeout=0.25)
                    except queue.Empty:
                        continue
                    while data:
                        data = data[stream.write(data):]
        except OSError:
            pass  # console closed during a write

    def write(self, text: str) -> None:
        if self.poll() is not None:
            raise ValueError("This terminal has exited. Start a new terminal.")
        data = text.encode()
        if len(data) > 65536:
            raise ValueError("Terminal input is limited to 64 KB.")
        try:
            self.inputs.put_nowait(data)
        except queue.Full:
            raise ValueError("Terminal input is blocked; try again when the shell is ready.") from None

    def resize(self, rows: int, cols: int) -> None:
        with self.console_lock:
            if self.console:
                hr = resize(self.console, max(2, min(rows, 200)) << 16 | max(10, min(cols, 500)))
                if hr:
                    raise OSError(f"Could not resize Windows pseudoconsole: {hr:#x}")

    def close(self) -> None:
        self._close_console()
        self.done.wait(timeout=5)
