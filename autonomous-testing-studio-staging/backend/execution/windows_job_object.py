
import ctypes
import os
from ctypes import wintypes


# Windows Job Object information classes
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_CPU_RATE_CONTROL_INFORMATION = 15

# Job Object limit flags
_JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
_JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

# CPU rate control flags
_JOB_OBJECT_CPU_RATE_CONTROL_ENABLE = 0x00000001
_JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP = 0x00000004

DEFAULT_MEMORY_LIMIT_BYTES = 2 * 1024 * 1024 * 1024
DEFAULT_CPU_RATE_PERCENT = 50
DEFAULT_ACTIVE_PROCESS_LIMIT = 20


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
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


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_ulonglong),
        ("WriteOperationCount", ctypes.c_ulonglong),
        ("OtherOperationCount", ctypes.c_ulonglong),
        ("ReadTransferCount", ctypes.c_ulonglong),
        ("WriteTransferCount", ctypes.c_ulonglong),
        ("OtherTransferCount", ctypes.c_ulonglong),
    ]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class JOBOBJECT_CPU_RATE_CONTROL_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("ControlFlags", wintypes.DWORD),
        ("CpuRate", wintypes.DWORD),
    ]


def _get_kernel32():
    if os.name != "nt":
        raise OSError("Windows Job Objects are supported only on Windows.")

    return ctypes.WinDLL("kernel32", use_last_error=True)


def _check_windows_result(success, operation):
    if not success:
        error_code = ctypes.get_last_error()
        raise OSError(
            error_code,
            f"{operation} failed: {ctypes.FormatError(error_code)}",
        )



def _validate_integer(name, value, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer.")

    if not minimum <= value <= maximum:
        raise ValueError(f"{name} is outside the allowed range.")


def _validate_handle(handle):
    if isinstance(handle, bool) or not isinstance(handle, int):
        raise TypeError("Job Object handle must be a valid integer.")

    maximum = (1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1

    if not 1 <= handle <= maximum:
        raise ValueError("Invalid Job Object handle.")



def _close_handle(kernel32, handle, operation):
    _check_windows_result(
        kernel32.CloseHandle(handle),
        operation,
    )


def create_job_object(
    memory_limit_bytes=DEFAULT_MEMORY_LIMIT_BYTES,
    cpu_rate_percent=DEFAULT_CPU_RATE_PERCENT,
    active_process_limit=DEFAULT_ACTIVE_PROCESS_LIMIT,
):
    """Create and configure one restricted Job Object per execution."""

    _validate_integer(
        "memory_limit_bytes",
        memory_limit_bytes,
        1,
        (1 << (ctypes.sizeof(ctypes.c_size_t) * 8)) - 1,
    )
    _validate_integer("cpu_rate_percent", cpu_rate_percent, 1, 100)
    _validate_integer(
        "active_process_limit",
        active_process_limit,
        1,
        0xFFFFFFFF,
    )

    kernel32 = _get_kernel32()

    kernel32.CreateJobObjectW.argtypes = [
        wintypes.LPVOID,
        wintypes.LPCWSTR,
    ]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE

    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    handle = kernel32.CreateJobObjectW(None, None)

    if not handle:
        _check_windows_result(False, "CreateJobObjectW")

    try:
        limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()

        limits.BasicLimitInformation.LimitFlags = (
            _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            | _JOB_OBJECT_LIMIT_JOB_MEMORY
            | _JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        )

        limits.BasicLimitInformation.ActiveProcessLimit = (
            active_process_limit
        )

        limits.JobMemoryLimit = memory_limit_bytes

        _check_windows_result(
            kernel32.SetInformationJobObject(
                handle,
                _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                ctypes.byref(limits),
                ctypes.sizeof(limits),
            ),
            "SetInformationJobObject(memory/process limits)",
        )

        cpu_limits = JOBOBJECT_CPU_RATE_CONTROL_INFORMATION()

        cpu_limits.ControlFlags = (
            _JOB_OBJECT_CPU_RATE_CONTROL_ENABLE
            | _JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP
        )

        # Windows CPU rate uses units of 1/100 of one percent.
        cpu_limits.CpuRate = cpu_rate_percent * 100

        _check_windows_result(
            kernel32.SetInformationJobObject(
                handle,
                _JOB_OBJECT_CPU_RATE_CONTROL_INFORMATION,
                ctypes.byref(cpu_limits),
                ctypes.sizeof(cpu_limits),
            ),
            "SetInformationJobObject(CPU limit)",
        )

        return handle

    except Exception as operation_error:
        try:
            _close_handle(
                kernel32,
                handle,
                "CloseHandle(Job Object after configuration failure)",
            )
        except Exception as cleanup_error:
            raise RuntimeError(
                "Job Object configuration failed and its handle "
                f"could not be closed: {cleanup_error}"
            ) from operation_error

        raise


def assign_process_to_job(handle, process_id):
    """Assign a running worker to its execution Job Object."""

    _validate_handle(handle)
    _validate_integer("process_id", process_id, 1, 0xFFFFFFFF)

    kernel32 = _get_kernel32()

    kernel32.OpenProcess.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    kernel32.OpenProcess.restype = wintypes.HANDLE

    kernel32.AssignProcessToJobObject.argtypes = [
        wintypes.HANDLE,
        wintypes.HANDLE,
    ]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    # PROCESS_SET_QUOTA | PROCESS_TERMINATE
    process_handle = kernel32.OpenProcess(
        0x0100 | 0x0001,
        False,
        process_id,
    )

    if not process_handle:
        _check_windows_result(False, "OpenProcess")

    try:
        _check_windows_result(
            kernel32.AssignProcessToJobObject(
                handle,
                process_handle,
            ),
            "AssignProcessToJobObject",
        )
    except Exception as operation_error:
        try:
            _close_handle(
                kernel32,
                process_handle,
                "CloseHandle(process after assignment failure)",
            )
        except Exception as cleanup_error:
            raise RuntimeError(
                "Process assignment failed and its process handle "
                f"could not be closed: {cleanup_error}"
            ) from operation_error

        raise
    else:
        _close_handle(
            kernel32,
            process_handle,
            "CloseHandle(process)",
        )


def close_job_object(handle):
    """Close the Job Object handle and trigger kill-on-close cleanup."""

    if handle is None:
        return

    _validate_handle(handle)

    kernel32 = _get_kernel32()

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    _close_handle(
        kernel32,
        handle,
        "CloseHandle(Job Object)",
    )

def terminate_job_object(handle, exit_code=1):
    """Terminate every process currently assigned to this Job Object."""

    _validate_handle(handle)
    _validate_integer("exit_code", exit_code, 0, 0xFFFFFFFF)

    kernel32 = _get_kernel32()

    kernel32.TerminateJobObject.argtypes = [
        wintypes.HANDLE,
        wintypes.UINT,
    ]
    kernel32.TerminateJobObject.restype = wintypes.BOOL

    _check_windows_result(
        kernel32.TerminateJobObject(handle, exit_code),
        "TerminateJobObject",
    )

