import pytest

import backend.execution.process_supervisor as supervisor


class FakeConnection:
    def __init__(
        self,
        message=None,
        poll_result=True,
        recv_error=None,
    ):
        self.message = message
        self.poll_result = poll_result
        self.recv_error = recv_error
        self.closed = False

    def poll(self, timeout=None):
        return self.poll_result

    def recv(self):
        if self.recv_error:
            raise self.recv_error
        return self.message

    def close(self):
        self.closed = True

class FakeEvent:
    def __init__(self):
        self.is_set = False

    def set(self):
        self.is_set = True

    def wait(self, timeout=None):
        return self.is_set

class FakeProcess:
    def __init__(
        self,
        start_error=None,
        alive_after_start=False,
    ):
        self.pid = None
        self.started = False
        self.alive = False
        self.start_error = start_error
        self.alive_after_start = alive_after_start
        self.terminated = False
        self.killed = False
        self.closed = False

    def start(self):
        if self.start_error:
            raise self.start_error

        self.started = True
        self.pid = 12345
        self.alive = self.alive_after_start

    def is_alive(self):
        if not self.started:
            raise AssertionError("Process has not been started")

        return self.alive

    def join(self, timeout=None):
        pass

    def terminate(self):
        self.terminated = True
        self.alive = False

    def kill(self):
        self.killed = True
        self.alive = False

    def close(self):
        self.closed = True


class FakeContext:
    def __init__(
        self,
        message=None,
        poll_result=True,
        recv_error=None,
        start_error=None,
        alive_after_start=False,
        
    ):
        self.receive = FakeConnection(
            message=message,
            poll_result=poll_result,
            recv_error=recv_error,
        )

        self.send = FakeConnection()
        self.event = None
        self.pipe_created = False

        self.start_error = start_error
        self.alive_after_start = alive_after_start
        self.process = None

    def Pipe(self, duplex=False):
        assert duplex is False
        self.pipe_created = True
        return self.receive, self.send

    def Event(self):
        self.event = FakeEvent()
        return self.event

    def Process(self, target, args, daemon=False):
        self.process_args = args
        self.process = FakeProcess(
            start_error=self.start_error,
            alive_after_start=self.alive_after_start,
        )
        return self.process


def install_fake_context(monkeypatch, context):
    monkeypatch.setattr(
        supervisor.multiprocessing,
        "get_context",
        lambda method: context,
    )
    monkeypatch.setattr(
        supervisor,
        "create_job_object",
        lambda *args, **kwargs: "fake-job",
    )

    monkeypatch.setattr(
        supervisor,
        "assign_process_to_job",
        lambda handle, process_id: None,
    )

    monkeypatch.setattr(
        supervisor,
        "close_job_object",
        lambda handle: None,
    )


def test_unstarted_process_cleanup_is_safe():
    process = FakeProcess()

    assert supervisor._process_started(process) is False
    assert supervisor._process_is_alive(process) is False

    supervisor._terminate_process_tree(process)

    assert process.terminated is False
    assert process.killed is False


def test_process_start_failure_returns_error(monkeypatch):
    context = FakeContext(
        start_error=RuntimeError("simulated startup failure")
    )

    install_fake_context(monkeypatch, context)

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result["status"] == "error"
    assert result["error_message"] == "Execution supervisor failed."

    assert context.receive.closed is True
    assert context.send.closed is True

    assert context.process.started is False


def test_worker_result_is_returned(monkeypatch):
    expected_result = {
        "status": "passed",
        "error_message": None,
        "duration_ms": 120,
        "screenshot_path": None,
        "trace_path": None,
        "evidence_suppressed_for_secrets": False,
    }

    context = FakeContext(
        message={
            "kind": "result",
            "result": expected_result,
        }
    )

    install_fake_context(monkeypatch, context)

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result == expected_result
    assert context.process.closed is True


def test_worker_crash_returns_error(monkeypatch):
    context = FakeContext(
        poll_result=True,
        recv_error=EOFError(),
    )

    install_fake_context(monkeypatch, context)

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result["status"] == "error"
    assert "without returning a result" in result["error_message"]


def test_execution_timeout_terminates_worker(monkeypatch):
    context = FakeContext(
        poll_result=False,
        alive_after_start=True,
    )

    install_fake_context(monkeypatch, context)

    monkeypatch.setattr(
        supervisor,
        "MAX_EXECUTION_DURATION_MS",
        10,
    )

    # Prevent an actual Windows taskkill command during this unit test.
    monkeypatch.setattr(
        supervisor.subprocess,
        "run",
        lambda *args, **kwargs: None,
    )

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result["status"] == "timed_out"
    assert context.process.terminated is True


def test_job_object_creation_failure_prevents_worker_start(monkeypatch):
    context = FakeContext()

    install_fake_context(monkeypatch, context)

    def fail_job_creation(*args, **kwargs):
        raise OSError("simulated Job Object creation failure")

    monkeypatch.setattr(
        supervisor,
        "create_job_object",
        fail_job_creation,
    )

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result["status"] == "error"
    assert result["error_message"] == "Execution supervisor failed."

    # No worker should be started if Job Object creation fails.
    assert context.process is None
    # Pipe must not be created when Job Object creation fails.
    assert context.pipe_created is False

    # No worker should be started.
    assert context.process is None
    


def test_job_assignment_failure_blocks_worker_authorization(monkeypatch):
    context = FakeContext(alive_after_start=True)

    install_fake_context(monkeypatch, context)

    assignment_attempted = []

    def fail_assignment(handle, process_id):
        assignment_attempted.append((handle, process_id))

        # Worker must not have received authorization yet.
        assert context.event.is_set is False

        raise OSError("simulated Job Object assignment failure")

    monkeypatch.setattr(
        supervisor,
        "assign_process_to_job",
        fail_assignment,
    )

    closed_jobs = []

    monkeypatch.setattr(
        supervisor,
        "close_job_object",
        lambda handle: closed_jobs.append(handle),
    )

    monkeypatch.setattr(
        supervisor.subprocess,
        "run",
        lambda *args, **kwargs: None,
    )

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result["status"] == "error"
    assert result["error_message"] == "Execution supervisor failed."

    assert len(assignment_attempted) == 1
    assert context.event.is_set is False

    # The unassigned worker must be terminated.
    assert context.process.terminated is True

    assert closed_jobs == ["fake-job"]


def test_worker_authorized_only_after_successful_job_assignment(
    monkeypatch,
):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {
                "status": "passed",
                "error_message": None,
                "duration_ms": 100,
                "screenshot_path": None,
                "trace_path": None,
                "evidence_suppressed_for_secrets": False,
            },
        }
    )

    install_fake_context(monkeypatch, context)

    created_job_configs = []

    def tracked_create_job_object(**kwargs):
        created_job_configs.append(kwargs)
        return "fake-job"

    monkeypatch.setattr(
        supervisor,
        "create_job_object",
        tracked_create_job_object,
    )

    events = []

    def successful_assignment(handle, process_id):
        assert handle == "fake-job"
        assert context.event.is_set is False
        events.append("assigned")

    def tracked_close(handle):
        events.append("closed")

    monkeypatch.setattr(
        supervisor,
        "assign_process_to_job",
        successful_assignment,
    )

    monkeypatch.setattr(
        supervisor,
        "close_job_object",
        tracked_close,
    )

    original_set = FakeEvent.set

    def tracked_set(event):
        events.append("authorized")
        original_set(event)

    monkeypatch.setattr(FakeEvent, "set", tracked_set)

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result["status"] == "passed"
    assert context.event.is_set is True

    assert created_job_configs == [
        {
            "memory_limit_bytes": (
                supervisor.EXECUTION_SETTINGS.memory_limit_mb
                * 1024 * 1024
            ),
            "cpu_rate_percent": (
                supervisor.EXECUTION_SETTINGS.cpu_rate_percent
            ),
            "active_process_limit": (
                supervisor.EXECUTION_SETTINGS.active_process_limit
            ),
        }
    ]

    assert events == [
        "assigned",
        "authorized",
        "closed",
    ]


def test_job_object_cleanup_failure_returns_error_and_triggers_fallback(
    monkeypatch,
):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {
                "status": "passed",
                "error_message": None,
                "duration_ms": 100,
                "screenshot_path": None,
                "trace_path": None,
                "evidence_suppressed_for_secrets": False,
            },
        }
    )

    install_fake_context(monkeypatch, context)

    def fail_job_cleanup(handle):
        raise OSError("simulated Job Object cleanup failure")

    cleanup_attempts = []

    monkeypatch.setattr(
        supervisor,
        "close_job_object",
        fail_job_cleanup,
    )

    monkeypatch.setattr(
        supervisor,
        "_terminate_process_tree",
        lambda process: cleanup_attempts.append(process),
    )

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result["status"] == "error"
    assert "Job Object cleanup failed." in result["error_message"]

    # Fallback must run even if the worker has already exited.
    assert cleanup_attempts == [context.process]
    # Worker handle must still be closed after cleanup failure.
    assert context.process.closed is True

def test_non_windows_platform_rejects_execution_before_worker_creation(
    monkeypatch,
):
    class FakeOS:
        name = "posix"

    monkeypatch.setattr(supervisor, "os", FakeOS())

    def unexpected_context_creation(method):
        pytest.fail(
            "Multiprocessing context must not be created "
            "on an unsupported platform."
        )

    monkeypatch.setattr(
        supervisor.multiprocessing,
        "get_context",
        unexpected_context_creation,
    )

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result["status"] == "error"
    assert "isolation is not available" in result["error_message"]
def test_worker_still_alive_after_result_must_not_return_success(
    monkeypatch,
):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {
                "status": "passed",
                "error_message": None,
                "duration_ms": 100,
                "screenshot_path": None,
                "trace_path": None,
                "evidence_suppressed_for_secrets": False,
            },
        },
        alive_after_start=True,
    )

    install_fake_context(monkeypatch, context)

    termination_attempts = []

    def terminate_worker(process):
        termination_attempts.append(process)
        process.alive = False

    monkeypatch.setattr(
        supervisor,
        "_terminate_process_tree",
        terminate_worker,
    )

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result["status"] == "error"
    assert termination_attempts == [context.process]
    assert context.process.alive is False
    
def test_worker_still_alive_after_result_must_not_return_success(
    monkeypatch,
):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {
                "status": "passed",
                "error_message": None,
                "duration_ms": 100,
                "screenshot_path": None,
                "trace_path": None,
                "evidence_suppressed_for_secrets": False,
            },
        },
        alive_after_start=True,
    )

    install_fake_context(monkeypatch, context)

    termination_attempts = []

    def terminate_worker(process):
        termination_attempts.append(process)
        process.alive = False

    monkeypatch.setattr(
        supervisor,
        "_terminate_process_tree",
        terminate_worker,
    )

    result = supervisor.execute_playwright_supervised(
        application_url="http://localhost:8000",
        execution_steps=[],
    )

    assert result["status"] == "error"
    assert termination_attempts == [context.process]
    assert context.process.alive is False
