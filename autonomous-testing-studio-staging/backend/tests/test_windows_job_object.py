import pytest

import backend.execution.windows_job_object as job


@pytest.mark.parametrize(
    "kwargs",
    [
        {"memory_limit_bytes": True},
        {"memory_limit_bytes": 0},
        {"memory_limit_bytes": -1},
        {"memory_limit_bytes": 1024.5},
        {"memory_limit_bytes": "2048"},
        {"cpu_rate_percent": True},
        {"cpu_rate_percent": 0},
        {"cpu_rate_percent": 101},
        {"cpu_rate_percent": 50.5},
        {"active_process_limit": True},
        {"active_process_limit": 0},
        {"active_process_limit": 20.5},
        {"active_process_limit": "20"},
    ],
)
def test_create_job_object_rejects_invalid_configuration(
    monkeypatch,
    kwargs,
):
    def unexpected_windows_api():
        pytest.fail("Windows API must not be called for invalid input.")

    monkeypatch.setattr(job, "_get_kernel32", unexpected_windows_api)

    with pytest.raises((TypeError, ValueError)):
        job.create_job_object(**kwargs)


@pytest.mark.parametrize(
    "handle, process_id",
    [
        (None, 1234),
        (0, 1234),
        (True, 1234),
        ("handle", 1234),
        (123, True),
        (123, 0),
        (123, -1),
        (123, 1.5),
        (123, "1234"),
    ],
)
def test_assign_process_rejects_invalid_arguments(
    monkeypatch,
    handle,
    process_id,
):
    def unexpected_windows_api():
        pytest.fail("Windows API must not be called for invalid input.")

    monkeypatch.setattr(job, "_get_kernel32", unexpected_windows_api)

    with pytest.raises((TypeError, ValueError)):
        job.assign_process_to_job(handle, process_id)


@pytest.mark.parametrize(
    "handle, exit_code",
    [
        (None, 1),
        (0, 1),
        (True, 1),
        ("handle", 1),
        (123, True),
        (123, -1),
        (123, 1.5),
        (123, "1"),
        (123, 4294967296),
    ],
)
def test_terminate_job_rejects_invalid_arguments(
    monkeypatch,
    handle,
    exit_code,
):
    def unexpected_windows_api():
        pytest.fail("Windows API must not be called for invalid input.")

    monkeypatch.setattr(job, "_get_kernel32", unexpected_windows_api)

    with pytest.raises((TypeError, ValueError)):
        job.terminate_job_object(handle, exit_code)


def test_close_job_object_accepts_none():
    job.close_job_object(None)

class FakeWindowsFunction:
    def __init__(self, result=True):
        self.result = result
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        return self.result


class FakeKernel32:
    def __init__(self):
        self.CreateJobObjectW = FakeWindowsFunction(123)
        self.SetInformationJobObject = FakeWindowsFunction(True)
        self.CloseHandle = FakeWindowsFunction(True)
        self.OpenProcess = FakeWindowsFunction(456)
        self.AssignProcessToJobObject = FakeWindowsFunction(True)
        self.TerminateJobObject = FakeWindowsFunction(True)


def install_fake_windows_api(monkeypatch, kernel32):
    monkeypatch.setattr(job, "_get_kernel32", lambda: kernel32)

    def check_result(success, operation):
        if not success:
            raise OSError(f"{operation} failed")

    monkeypatch.setattr(job, "_check_windows_result", check_result)


def test_create_job_object_closes_handle_after_configuration_failure(
    monkeypatch,
):
    kernel32 = FakeKernel32()
    kernel32.SetInformationJobObject = FakeWindowsFunction(False)

    install_fake_windows_api(monkeypatch, kernel32)

    with pytest.raises(OSError, match="SetInformationJobObject"):
        job.create_job_object()

    assert len(kernel32.CloseHandle.calls) == 1
    assert kernel32.CloseHandle.calls[0][0] == 123


def test_create_job_object_reports_cleanup_failure(
    monkeypatch,
):
    kernel32 = FakeKernel32()
    kernel32.SetInformationJobObject = FakeWindowsFunction(False)
    kernel32.CloseHandle = FakeWindowsFunction(False)

    install_fake_windows_api(monkeypatch, kernel32)

    with pytest.raises(RuntimeError, match="could not be closed"):
        job.create_job_object()


def test_assignment_failure_closes_process_handle(
    monkeypatch,
):
    kernel32 = FakeKernel32()
    kernel32.AssignProcessToJobObject = FakeWindowsFunction(False)

    install_fake_windows_api(monkeypatch, kernel32)

    with pytest.raises(OSError, match="AssignProcessToJobObject"):
        job.assign_process_to_job(123, 456)

    assert len(kernel32.CloseHandle.calls) == 1
    assert kernel32.CloseHandle.calls[0][0] == 456


def test_assignment_and_process_handle_cleanup_failure(
    monkeypatch,
):
    kernel32 = FakeKernel32()
    kernel32.AssignProcessToJobObject = FakeWindowsFunction(False)
    kernel32.CloseHandle = FakeWindowsFunction(False)

    install_fake_windows_api(monkeypatch, kernel32)

    with pytest.raises(RuntimeError, match="could not be closed"):
        job.assign_process_to_job(123, 456)


def test_successful_assignment_reports_process_handle_cleanup_failure(
    monkeypatch,
):
    kernel32 = FakeKernel32()
    kernel32.CloseHandle = FakeWindowsFunction(False)

    install_fake_windows_api(monkeypatch, kernel32)

    with pytest.raises(OSError, match="CloseHandle"):
        job.assign_process_to_job(123, 456)

    assert len(kernel32.AssignProcessToJobObject.calls) == 1
    assert len(kernel32.CloseHandle.calls) == 1


def test_close_job_object_reports_api_failure(monkeypatch):
    kernel32 = FakeKernel32()
    kernel32.CloseHandle = FakeWindowsFunction(False)

    install_fake_windows_api(monkeypatch, kernel32)

    with pytest.raises(OSError, match="CloseHandle"):
        job.close_job_object(123)


def test_terminate_job_object_reports_api_failure(monkeypatch):
    kernel32 = FakeKernel32()
    kernel32.TerminateJobObject = FakeWindowsFunction(False)

    install_fake_windows_api(monkeypatch, kernel32)

    with pytest.raises(OSError, match="TerminateJobObject"):
        job.terminate_job_object(123, 1)

    assert len(kernel32.TerminateJobObject.calls) == 1
