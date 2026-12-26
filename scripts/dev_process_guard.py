"""Windows process identity and ancestry helper for the development launcher.

Uses only Windows APIs from the Python standard library.  The launcher uses
creation time plus executable path to defend against PID reuse and a Toolhelp
snapshot to prove parent/child ownership without WMI/CIM permissions.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
from ctypes import wintypes


TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
MAX_PATH = 260


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    ]


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.GetProcessTimes.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
]
kernel32.GetProcessTimes.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


def _process_snapshot() -> dict[int, int]:
    handle = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if handle == INVALID_HANDLE_VALUE:
        raise OSError(ctypes.get_last_error(), "CreateToolhelp32Snapshot failed")
    parents: dict[int, int] = {}
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not kernel32.Process32FirstW(handle, ctypes.byref(entry)):
            raise OSError(ctypes.get_last_error(), "Process32FirstW failed")
        while True:
            parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            if not kernel32.Process32NextW(handle, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(handle)
    return parents


def _identity(pid: int) -> dict[str, object]:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        raise ProcessLookupError(pid)
    try:
        created = wintypes.FILETIME()
        exited = wintypes.FILETIME()
        kernel = wintypes.FILETIME()
        user = wintypes.FILETIME()
        if not kernel32.GetProcessTimes(
            handle,
            ctypes.byref(created),
            ctypes.byref(exited),
            ctypes.byref(kernel),
            ctypes.byref(user),
        ):
            raise OSError(ctypes.get_last_error(), "GetProcessTimes failed")
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            error_code = ctypes.get_last_error()
            # A just-exited Windows launcher stub can still be opened briefly,
            # while its image path is no longer queryable.
            if error_code in {6, 31, 87}:
                raise ProcessLookupError(pid)
            raise OSError(error_code, "QueryFullProcessImageNameW failed")
        ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime
        return {"pid": pid, "created_ticks": str(ticks), "path": os.path.abspath(buffer.value)}
    finally:
        kernel32.CloseHandle(handle)


def _descendants(root_pid: int, parents: dict[int, int]) -> list[int]:
    found: list[int] = []
    frontier = [root_pid]
    while frontier:
        parent = frontier.pop(0)
        children = sorted(pid for pid, ppid in parents.items() if ppid == parent and pid not in found)
        found.extend(children)
        frontier.extend(children)
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="action", required=True)
    identity_parser = subparsers.add_parser("identity")
    identity_parser.add_argument("--pid", type=int, required=True)
    tree_parser = subparsers.add_parser("tree")
    tree_parser.add_argument("--root-pid", type=int, required=True)
    descendant_parser = subparsers.add_parser("is-descendant")
    descendant_parser.add_argument("--root-pid", type=int, required=True)
    descendant_parser.add_argument("--candidate-pid", type=int, required=True)
    args = parser.parse_args()

    try:
        if args.action == "identity":
            print(json.dumps(_identity(args.pid), separators=(",", ":")))
            return 0
        parents = _process_snapshot()
        descendants = _descendants(args.root_pid, parents)
        if args.action == "tree":
            print(json.dumps({"root_pid": args.root_pid, "descendants": descendants}, separators=(",", ":")))
            return 0
        result = args.candidate_pid == args.root_pid or args.candidate_pid in descendants
        print("true" if result else "false")
        return 0 if result else 3
    except ProcessLookupError:
        return 2
    except OSError as exc:
        inspected_pid = getattr(args, "pid", None)
        print(f"process_guard_error={exc}; pid={inspected_pid}", file=sys.stderr)
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
