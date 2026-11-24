import ctypes
import sys
from pathlib import Path
from ctypes import wintypes

BACKEND_DIR = Path(__file__).resolve().parents[1].parent
sys.path.insert(0, str(BACKEND_DIR))

from backend.execution.windows_job_object import (
    create_job_object,
    close_job_object,
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
    JOBOBJECT_CPU_RATE_CONTROL_INFORMATION,
)

JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_CPU_RATE_CONTROL_INFORMATION = 15

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

kernel32.QueryInformationJobObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryInformationJobObject.restype = wintypes.BOOL


def read_job_information(handle, info_class, structure):
    value = structure()
    returned = wintypes.DWORD()

    success = kernel32.QueryInformationJobObject(
        handle,
        info_class,
        ctypes.byref(value),
        ctypes.sizeof(value),
        ctypes.byref(returned),
    )

    if not success:
        error = ctypes.get_last_error()
        raise OSError(error, ctypes.FormatError(error))

    return value


def main():
    memory_limit = 512 * 1024 * 1024
    cpu_limit = 25
    active_limit = 3

    handle = None

    try:
        print("Creating diagnostic Job Object...")

        handle = create_job_object(
            memory_limit_bytes=memory_limit,
            cpu_rate_percent=cpu_limit,
            active_process_limit=active_limit,
        )

        memory_info = read_job_information(
            handle,
            JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        )

        cpu_info = read_job_information(
            handle,
            JOB_OBJECT_CPU_RATE_CONTROL_INFORMATION,
            JOBOBJECT_CPU_RATE_CONTROL_INFORMATION,
        )

        actual_memory = memory_info.JobMemoryLimit
        actual_active = (
            memory_info.BasicLimitInformation.ActiveProcessLimit
        )
        actual_cpu = cpu_info.CpuRate
        actual_cpu_percent = actual_cpu / 100

        print("\nConfigured vs Windows API read-back:")
        print(f"Memory: {actual_memory:,} bytes")
        print(f"CPU: {actual_cpu_percent:.2f}%")
        print(f"Active processes: {actual_active}")

        assert actual_memory == memory_limit
        assert actual_active == active_limit
        assert actual_cpu == cpu_limit * 100

        print("\nJOB OBJECT CONFIGURATION READ-BACK: PASS")

    finally:
        if handle is not None:
            close_job_object(handle)
            print("Diagnostic Job Object closed.")


if __name__ == "__main__":
    main()
