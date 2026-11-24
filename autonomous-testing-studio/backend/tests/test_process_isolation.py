from types import SimpleNamespace
import subprocess

import pytest

from backend.execution import process_isolation


class FakeProcess:
    def __init__(
        self,
        alive=True,
        terminate_stops=True,
        kill_stops=True,
    ):
        self.pid = 12345
        self.alive = alive
        self.terminate_stops = terminate_stops
        self.kill_stops = kill_stops
        self.terminated = False
        self.killed = False
        self.join_calls = []

    def is_alive(self):
        return self.alive

    def terminate(self):
        self.terminated = True
        if self.terminate_stops:
            self.alive = False

    def kill(self):
        self.killed = True
        if self.kill_stops:
            self.alive = False

    def join(self, timeout=None):
        self.join_calls.append(timeout)


class UnstartedProcess:
    pid = None


def test_unstarted_process_cleanup_is_safe():
    process = UnstartedProcess()

    assert process_isolation.process_started(process) is False
    assert process_isolation.process_is_alive(process) is False

    process_isolation.terminate_process_tree(process)

    assert process.pid is None


def test_process_is_terminated_when_alive():
    process = FakeProcess(alive=True)

    process_isolation.terminate_process_tree(
        process,
        os_module=SimpleNamespace(name="posix"),
    )

    assert process.terminated is True
    assert process.killed is False
    assert process.alive is False
    assert len(process.join_calls) == 1


def test_kill_fallback_runs_when_terminate_does_not_stop_process():
    process = FakeProcess(
        alive=True,
        terminate_stops=False,
        kill_stops=True,
    )

    process_isolation.terminate_process_tree(
        process,
        os_module=SimpleNamespace(name="posix"),
    )

    assert process.terminated is True
    assert process.killed is True
    assert process.alive is False
    assert len(process.join_calls) == 2


def test_windows_taskkill_timeout_falls_back_to_terminate():
    process = FakeProcess(alive=True)
    calls = []

    def fail_taskkill(*args, **kwargs):
        calls.append((args, kwargs))
        raise subprocess.TimeoutExpired(
            cmd="taskkill",
            timeout=kwargs["timeout"],
        )

    fake_subprocess = SimpleNamespace(
        run=fail_taskkill,
        TimeoutExpired=subprocess.TimeoutExpired,
    )

    process_isolation.terminate_process_tree(
        process,
        os_module=SimpleNamespace(name="nt"),
        subprocess_module=fake_subprocess,
    )

    assert len(calls) == 1
    assert process.terminated is True
    assert process.alive is False


def test_runtime_error_is_raised_when_process_survives_kill():
    process = FakeProcess(
        alive=True,
        terminate_stops=False,
        kill_stops=False,
    )

    with pytest.raises(
        RuntimeError,
        match="remained alive after terminate and kill attempts",
    ):
        process_isolation.terminate_process_tree(
            process,
            os_module=SimpleNamespace(name="posix"),
        )

    assert process.terminated is True
    assert process.killed is True
    assert process.alive is True
    assert len(process.join_calls) == 2


def test_job_object_cleanup_success_does_not_trigger_fallback():
    calls = []

    errors, fallback_attempted = (
        process_isolation.cleanup_job_object(
            job_handle="fake-job",
            process=None,
            close_job_object=lambda handle: calls.append(
                ("close", handle)
            ),
            terminate_job_object=lambda handle: calls.append(
                ("terminate", handle)
            ),
            terminate_process_tree=lambda process: calls.append(
                ("process_tree", process)
            ),
        )
    )

    assert errors == []
    assert fallback_attempted is False
    assert calls == [("close", "fake-job")]


def test_job_object_close_failure_triggers_all_fallbacks():
    calls = []

    def close_job(handle):
        calls.append(("close", handle))
        if calls.count(("close", handle)) == 1:
            raise OSError("close failed")

    def terminate_job(handle):
        calls.append(("terminate", handle))

    def terminate_tree(process):
        calls.append(("process_tree", process))

    process = object()

    errors, fallback_attempted = (
        process_isolation.cleanup_job_object(
            job_handle="fake-job",
            process=process,
            close_job_object=close_job,
            terminate_job_object=terminate_job,
            terminate_process_tree=terminate_tree,
        )
    )

    assert fallback_attempted is True
    assert errors == [
         "Job Object cleanup failed."
    ]
    assert calls == [
        ("close", "fake-job"),
        ("terminate", "fake-job"),
        ("process_tree", process),
        ("close", "fake-job"),
    ]


def test_job_object_cleanup_reports_all_fallback_failures():
    def fail_close(handle):
        raise OSError("close failed")

    def fail_terminate(handle):
        raise RuntimeError("termination failed")

    def fail_process_tree(process):
        raise RuntimeError("process tree failed")

    errors, fallback_attempted = (
        process_isolation.cleanup_job_object(
            job_handle="fake-job",
            process=object(),
            close_job_object=fail_close,
            terminate_job_object=fail_terminate,
            terminate_process_tree=fail_process_tree,
        )
    )

    assert fallback_attempted is True
    assert len(errors) == 4
    assert errors == [
    "Job Object cleanup failed.",
    "Job Object termination fallback failed.",
    "Process-tree fallback failed.",
    "Job Object handle close retry failed.",
    ]


def test_job_object_cleanup_with_none_handle_is_safe():
    def unexpected_call(*args, **kwargs):
        pytest.fail("Cleanup must not run without a Job Object handle.")

    errors, fallback_attempted = (
        process_isolation.cleanup_job_object(
            job_handle=None,
            process=None,
            close_job_object=unexpected_call,
            terminate_job_object=unexpected_call,
            terminate_process_tree=unexpected_call,
        )
    )

    assert errors == []
    assert fallback_attempted is False
