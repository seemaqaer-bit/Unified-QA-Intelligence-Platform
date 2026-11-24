import ctypes
import multiprocessing
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.execution.windows_job_object import (
    create_job_object,
    assign_process_to_job,
    close_job_object,
)

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MAX_PATH = 260


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    ]


def process_snapshot():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    kernel32.CreateToolhelp32Snapshot.argtypes = [
        wintypes.DWORD, wintypes.DWORD
    ]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE

    kernel32.Process32FirstW.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)
    ]
    kernel32.Process32FirstW.restype = wintypes.BOOL

    kernel32.Process32NextW.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)
    ]
    kernel32.Process32NextW.restype = wintypes.BOOL

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    snapshot = kernel32.CreateToolhelp32Snapshot(
        TH32CS_SNAPPROCESS, 0
    )

    if snapshot == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())

    processes = []

    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)

        success = kernel32.Process32FirstW(
            snapshot, ctypes.byref(entry)
        )

        while success:
            processes.append({
                "pid": entry.th32ProcessID,
                "parent": entry.th32ParentProcessID,
                "name": entry.szExeFile,
            })

            success = kernel32.Process32NextW(
                snapshot, ctypes.byref(entry)
            )
    finally:
        kernel32.CloseHandle(snapshot)

    return processes


def descendants(root_pid):
    processes = process_snapshot()
    found = {root_pid}
    changed = True

    while changed:
        changed = False

        for item in processes:
            if item["parent"] in found and item["pid"] not in found:
                found.add(item["pid"])
                changed = True

    return [
        item for item in processes
        if item["pid"] in found
    ]


def is_process_in_job(pid, job_handle):
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    kernel32.OpenProcess.argtypes = [
        wintypes.DWORD, wintypes.BOOL, wintypes.DWORD
    ]
    kernel32.OpenProcess.restype = wintypes.HANDLE

    kernel32.IsProcessInJob.argtypes = [
        wintypes.HANDLE,
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.BOOL),
    ]
    kernel32.IsProcessInJob.restype = wintypes.BOOL

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    process_handle = kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION,
        False,
        pid,
    )

    if not process_handle:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        result = wintypes.BOOL()

        success = kernel32.IsProcessInJob(
            process_handle,
            job_handle,
            ctypes.byref(result),
        )

        if not success:
            raise ctypes.WinError(ctypes.get_last_error())

        return bool(result.value)
    finally:
        kernel32.CloseHandle(process_handle)


def diagnostic_worker(send_connection, authorization_event):
    try:
        if not authorization_event.wait(30):
            raise RuntimeError("Worker authorization timed out.")

        from playwright.sync_api import sync_playwright

        playwright = sync_playwright().start()
        browser = playwright.chromium.launch(headless=True)

        send_connection.send({
            "status": "ready",
            "worker_pid": os.getpid(),
            "browser_version": browser.version,
        })

        # Keep browser and worker alive for parent-side inspection.
        while True:
            time.sleep(1)

    except BaseException as exc:
        try:
            send_connection.send({
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            })
        except Exception:
            pass
    finally:
        send_connection.close()


def main():
    if os.name != "nt":
        raise RuntimeError("This diagnostic requires Windows.")

    context = multiprocessing.get_context("spawn")
    job_handle = None
    process = None
    receive_connection = None
    send_connection = None
    worker_pid = None
    success = False

    try:
        print("Creating Job Object...")
        job_handle = create_job_object()

        receive_connection, send_connection = context.Pipe(
            duplex=False
        )
        authorization_event = context.Event()

        process = context.Process(
            target=diagnostic_worker,
            args=(send_connection, authorization_event),
        )

        print("Starting worker...")
        process.start()
        worker_pid = process.pid

        send_connection.close()
        send_connection = None

        print("Assigning worker to Job Object:", worker_pid)
        assign_process_to_job(job_handle, worker_pid)

        print("Authorizing worker...")
        authorization_event.set()

        if not receive_connection.poll(45):
            raise RuntimeError("Worker did not report browser startup.")

        message = receive_connection.recv()

        if message.get("status") != "ready":
            raise RuntimeError(message.get("error", "Worker failed."))

        print("Browser version:", message["browser_version"])

        time.sleep(2)
        tree = descendants(worker_pid)

        print("\nProcess tree and Job Object membership:")

        all_members = True
        browser_found = False

        for item in tree:
            membership = is_process_in_job(
                item["pid"], job_handle
            )

            print(
                f"PID={item['pid']} "
                f"Parent={item['parent']} "
                f"Name={item['name']} "
                f"IsProcessInJob={membership}"
            )

            if not membership:
                all_members = False

            if item["name"].lower() == "chrome-headless-shell.exe":
                browser_found = True

        if not all_members:
            raise RuntimeError(
                "One or more worker descendants are outside the Job Object."
            )

        if not browser_found:
            raise RuntimeError(
                "Chromium browser process was not found in the worker tree."
            )

        print("\nMembership verification: PASS")
        print("Closing Job Object to test kill-on-close...")

        observed_pids = {
            item["pid"] for item in tree
        }

        close_job_object(job_handle)
        job_handle = None

        deadline = time.monotonic() + 15
        remaining_pids = set(observed_pids)

        while time.monotonic() < deadline:
            process.join(timeout=0.2)

            current_pids = {
                item["pid"] for item in process_snapshot()
            }

            remaining_pids = observed_pids.intersection(
                current_pids
            )

            if not process.is_alive() and not remaining_pids:
                break

            time.sleep(0.2)

        if process.is_alive() or remaining_pids:
            print("Remaining observed PIDs:", sorted(remaining_pids))
            print("Worker still alive:", process.is_alive())
            raise RuntimeError(
                "Job Object close did not terminate all observed processes."
            )

        print("All observed worker and browser PIDs have exited.")
        print("KILL_ON_JOB_CLOSE verification: PASS")
        success = True

    finally:
        if job_handle is not None:
            try:
                close_job_object(job_handle)
            except Exception as exc:
                print("Job Object cleanup error:", exc)

        if process is not None:
            process.join(timeout=5)

            if process.is_alive():
                process.terminate()
                process.join(timeout=5)

            if not process.is_alive():
                process.close()

        if receive_connection is not None:
            receive_connection.close()

        if send_connection is not None:
            send_connection.close()

    if not success:
        raise RuntimeError("Runtime diagnostic did not complete.")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
