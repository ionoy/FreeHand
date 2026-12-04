"""Windows Job Objects for tracking a shell and its descendants."""
from __future__ import annotations

import contextlib
import ctypes
import uuid
from ctypes import wintypes
from typing import Callable, Iterator


class _BasicLimitInformation(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _IOCounters(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_ulonglong),
        ("WriteOperationCount", ctypes.c_ulonglong),
        ("OtherOperationCount", ctypes.c_ulonglong),
        ("ReadTransferCount", ctypes.c_ulonglong),
        ("WriteTransferCount", ctypes.c_ulonglong),
        ("OtherTransferCount", ctypes.c_ulonglong),
    ]


class _ExtendedLimitInformation(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimitInformation),
        ("IoInfo", _IOCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _checked(result, _function, _args):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_create = _kernel32.CreateJobObjectW
_create.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_create.restype = wintypes.HANDLE
_create.errcheck = _checked
_configure = _kernel32.SetInformationJobObject
_configure.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_configure.restype = wintypes.BOOL
_configure.errcheck = _checked
_assign = _kernel32.AssignProcessToJobObject
_assign.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_assign.restype = wintypes.BOOL
_assign.errcheck = _checked
_terminate = _kernel32.TerminateJobObject
_terminate.argtypes = [wintypes.HANDLE, wintypes.UINT]
_terminate.restype = wintypes.BOOL
_terminate.errcheck = _checked
_close = _kernel32.CloseHandle
_close.argtypes = [wintypes.HANDLE]
_close.restype = wintypes.BOOL
_create_mutex = _kernel32.CreateMutexW
_create_mutex.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_create_mutex.restype = wintypes.HANDLE
_create_mutex.errcheck = _checked
_release_mutex = _kernel32.ReleaseMutex
_release_mutex.argtypes = [wintypes.HANDLE]
_release_mutex.restype = wintypes.BOOL
_release_mutex.errcheck = _checked

_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000


@contextlib.contextmanager
def job() -> Iterator[int]:
    handle = _create(None, None)
    try:
        limits = _ExtendedLimitInformation()
        limits.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        _configure(handle, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits))
        yield handle
    finally:
        _close(handle)


@contextlib.contextmanager
def launch_gate() -> Iterator[tuple[str, Callable[[], None]]]:
    name = f"Local\\Freehand-{uuid.uuid4()}"
    handle = _create_mutex(None, True, name)
    try:
        yield name, lambda: _release_mutex(handle)
    finally:
        _close(handle)


def assign(job_handle: int, process) -> None:
    _assign(job_handle, int(process._handle))


def terminate(job_handle: int) -> None:
    _terminate(job_handle, 1)
