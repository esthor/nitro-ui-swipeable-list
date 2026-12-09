"""CPU time and memory footprint of a macOS process, read with proc_pid_rusage, and its
internet sockets, read with proc_pidinfo.

Simulator apps are ordinary host processes, so this reads them from the Mac without
touching the app.
"""

from __future__ import annotations

import ctypes
import dataclasses

_U64 = ctypes.c_uint64
_RUSAGE_INFO_V4 = 4

# From <sys/proc_info.h> and <sys/socket.h>.
_PROC_PIDLISTFDS = 1
_PROC_PIDFDSOCKETINFO = 3
_PROX_FDTYPE_SOCKET = 2
# struct socket_fdinfo is a proc_fileinfo (24 bytes) and then a socket_info, whose
# soi_type, soi_protocol and soi_family follow a vinfo_stat (136 bytes) and two 64-bit fields.
_SOCKET_FDINFO_SIZE = 792
_SOI_TYPE_OFFSET = 176
_SOI_PROTOCOL_OFFSET = 180
_SOI_FAMILY_OFFSET = 184
_INET_FAMILIES = {2: "inet", 30: "inet6"}


class _RusageInfoV4(ctypes.Structure):
    _fields_ = [
        ("ri_uuid", ctypes.c_uint8 * 16),
        ("ri_user_time", _U64),
        ("ri_system_time", _U64),
        ("ri_pkg_idle_wkups", _U64),
        ("ri_interrupt_wkups", _U64),
        ("ri_pageins", _U64),
        ("ri_wired_size", _U64),
        ("ri_resident_size", _U64),
        ("ri_phys_footprint", _U64),
        ("ri_proc_start_abstime", _U64),
        ("ri_proc_exit_abstime", _U64),
        ("ri_child_user_time", _U64),
        ("ri_child_system_time", _U64),
        ("ri_child_pkg_idle_wkups", _U64),
        ("ri_child_interrupt_wkups", _U64),
        ("ri_child_pageins", _U64),
        ("ri_child_elapsed_abstime", _U64),
        ("ri_diskio_bytesread", _U64),
        ("ri_diskio_byteswritten", _U64),
        ("ri_cpu_time_qos_default", _U64),
        ("ri_cpu_time_qos_maintenance", _U64),
        ("ri_cpu_time_qos_background", _U64),
        ("ri_cpu_time_qos_utility", _U64),
        ("ri_cpu_time_qos_legacy", _U64),
        ("ri_cpu_time_qos_user_initiated", _U64),
        ("ri_cpu_time_qos_user_interactive", _U64),
        ("ri_billed_system_time", _U64),
        ("ri_serviced_system_time", _U64),
        ("ri_logical_writes", _U64),
        ("ri_lifetime_max_phys_footprint", _U64),
        ("ri_instructions", _U64),
        ("ri_cycles", _U64),
        ("ri_billed_energy", _U64),
        ("ri_serviced_energy", _U64),
        ("ri_interval_max_phys_footprint", _U64),
        ("ri_runnable_time", _U64),
    ]


class _ProcFdInfo(ctypes.Structure):
    _fields_ = [("proc_fd", ctypes.c_int32), ("proc_fdtype", ctypes.c_uint32)]


class _TimebaseInfo(ctypes.Structure):
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]


_libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
_libproc.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(_RusageInfoV4)]
_libproc.proc_pid_rusage.restype = ctypes.c_int
_libproc.proc_pidinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
_libproc.proc_pidinfo.restype = ctypes.c_int
_libproc.proc_pidfdinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
_libproc.proc_pidfdinfo.restype = ctypes.c_int
_libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
_libc.mach_timebase_info.argtypes = [ctypes.POINTER(_TimebaseInfo)]
_timebase = _TimebaseInfo()
_libc.mach_timebase_info(ctypes.byref(_timebase))
# rusage CPU times are in Mach absolute time units on Apple silicon.
_TICK_SECONDS = _timebase.numer / _timebase.denom / 1e9


@dataclasses.dataclass(frozen=True)
class Usage:
    """A process's CPU time so far and its current and peak memory footprint."""

    cpu_seconds: float
    footprint_bytes: int
    peak_footprint_bytes: int
    instructions: int


def usage(pid: int) -> Usage:
    """Reads a process's usage. Raises ProcessLookupError once it has exited."""
    info = _RusageInfoV4()
    if _libproc.proc_pid_rusage(pid, _RUSAGE_INFO_V4, ctypes.byref(info)) != 0:
        raise ProcessLookupError(pid)
    return Usage(
        cpu_seconds=(info.ri_user_time + info.ri_system_time) * _TICK_SECONDS,
        footprint_bytes=info.ri_phys_footprint,
        peak_footprint_bytes=info.ri_lifetime_max_phys_footprint,
        instructions=info.ri_instructions,
    )


@dataclasses.dataclass(frozen=True)
class InetSocket:
    """An internet socket a process holds open: its descriptor, family, type and protocol."""

    fd: int
    family: str
    type: int
    protocol: int


def inet_sockets(pid: int) -> list[InetSocket]:
    """The IPv4 and IPv6 sockets a process holds open, as `lsof -i` would list them.

    Reads the process's descriptors in-process, so it costs microseconds rather than the
    tenth of a second an `lsof` run takes. Raises ProcessLookupError once it has exited.
    """
    needed = _libproc.proc_pidinfo(pid, _PROC_PIDLISTFDS, 0, None, 0)
    if needed <= 0:
        raise ProcessLookupError(pid)
    # Room for descriptors opened between the two calls.
    count = needed // ctypes.sizeof(_ProcFdInfo) + 32
    fds = (_ProcFdInfo * count)()
    filled = _libproc.proc_pidinfo(pid, _PROC_PIDLISTFDS, 0, fds, ctypes.sizeof(fds))
    if filled <= 0:
        raise ProcessLookupError(pid)
    found = []
    info = ctypes.create_string_buffer(_SOCKET_FDINFO_SIZE)
    for entry in fds[: filled // ctypes.sizeof(_ProcFdInfo)]:
        if entry.proc_fdtype != _PROX_FDTYPE_SOCKET:
            continue
        # A descriptor closed since it was listed reads short, and is skipped.
        if _libproc.proc_pidfdinfo(pid, entry.proc_fd, _PROC_PIDFDSOCKETINFO, info, _SOCKET_FDINFO_SIZE) < _SOCKET_FDINFO_SIZE:
            continue
        family = int.from_bytes(info.raw[_SOI_FAMILY_OFFSET : _SOI_FAMILY_OFFSET + 4], "little", signed=True)
        if family in _INET_FAMILIES:
            found.append(
                InetSocket(
                    fd=entry.proc_fd,
                    family=_INET_FAMILIES[family],
                    type=int.from_bytes(info.raw[_SOI_TYPE_OFFSET : _SOI_TYPE_OFFSET + 4], "little", signed=True),
                    protocol=int.from_bytes(info.raw[_SOI_PROTOCOL_OFFSET : _SOI_PROTOCOL_OFFSET + 4], "little", signed=True),
                )
            )
    return found
