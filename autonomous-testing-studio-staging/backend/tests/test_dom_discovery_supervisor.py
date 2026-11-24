import pytest

import backend.execution.dom_discovery_supervisor as supervisor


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
        self.start_error = start_error
        self.alive_after_start = alive_after_start
        self.process = None
        self.target = None
        self.args = None

    def Pipe(self, duplex=False):
        assert duplex is False
        return self.receive, self.send

    def Process(self, target, args, daemon=False):
        self.target = target
        self.args = args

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


def test_unstarted_process_cleanup_is_safe():
    process = FakeProcess()

    assert supervisor._process_started(process) is False
    assert supervisor._process_is_alive(process) is False

    supervisor._terminate_process_tree(process)

    assert process.terminated is False
    assert process.killed is False


def test_invalid_timeout_returns_error():
    for timeout in (0, -1, True, "1000", None):
        result = supervisor.execute_dom_discovery_supervised(
            application_url="http://localhost:8000",
            timeout_ms=timeout,
        )

        assert result["status"] == "error"
        assert result["error_message"] == "Invalid discovery timeout."


def test_process_start_failure_returns_error(monkeypatch):
    context = FakeContext(
        start_error=RuntimeError("simulated startup failure")
    )

    install_fake_context(monkeypatch, context)

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "error"
    assert "DOM discovery supervisor failed." in result["error_message"]
    assert context.receive.closed is True
    assert context.send.closed is True
    assert context.process.started is False


def test_worker_result_is_returned(monkeypatch):
    expected_result = {
        "status": "success",
        "application_url": "http://localhost:8000",
        "page_title": "Test Application",
        "page_url": "http://localhost:8000",
        "total_discovered": 2,
        "verified_count": 1,
        "unresolved_count": 1,
        "elements": [],
        "duration_ms": 120,
        "message": "DOM discovery completed.",
    }

    context = FakeContext(
        message={
            "kind": "result",
            "result": expected_result,
        }
    )

    install_fake_context(monkeypatch, context)

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result == expected_result
    assert context.process.closed is True
    assert context.receive.closed is True
    assert context.send.closed is True


def test_worker_error_returns_structured_error(monkeypatch):
    context = FakeContext(
        message={
            "kind": "error",
            "error": "RuntimeError: simulated discovery failure",
        }
    )

    install_fake_context(monkeypatch, context)

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "error"
    assert "simulated discovery failure" in result["error_message"]


def test_worker_crash_returns_error(monkeypatch):
    context = FakeContext(
        recv_error=EOFError(),
    )

    install_fake_context(monkeypatch, context)

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "error"
    assert "without returning a result" in result["error_message"]


def test_invalid_worker_message_returns_error(monkeypatch):
    context = FakeContext(
        message={
            "kind": "unexpected",
        }
    )

    install_fake_context(monkeypatch, context)

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "error"
    assert "invalid result" in result["error_message"]


def test_discovery_timeout_terminates_worker(monkeypatch):
    context = FakeContext(
        poll_result=False,
        alive_after_start=True,
    )

    install_fake_context(monkeypatch, context)

    monkeypatch.setattr(
        supervisor.subprocess,
        "run",
        lambda *args, **kwargs: None,
    )

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
        timeout_ms=10,
    )

    assert result["status"] == "timed_out"
    assert context.process.terminated is True
    assert context.receive.closed is True
    assert context.send.closed is True


def test_timeout_is_capped_at_maximum_duration(monkeypatch):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {"status": "success"},
        }
    )

    install_fake_context(monkeypatch, context)

    supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
        timeout_ms=60000,
    )

    assert context.args[2] == supervisor.MAX_DISCOVERY_DURATION_MS


def test_spawn_context_is_used(monkeypatch):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {"status": "success"},
        }
    )

    received_method = []

    monkeypatch.setattr(
        supervisor.multiprocessing,
        "get_context",
        lambda method: (
            received_method.append(method) or context
        ),
    )

    supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert received_method == ["spawn"]


def test_process_start_failure_does_not_close_unstarted_process(monkeypatch):
    context = FakeContext(
        start_error=RuntimeError("startup failure")
    )

    install_fake_context(monkeypatch, context)

    supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert context.process.closed is False


def test_kill_fallback_runs_when_terminate_does_not_stop_process():
    class StubbornFakeProcess(FakeProcess):
        def terminate(self):
            self.terminated = True
            # Simulate a process that ignores terminate().
            self.alive = True

    process = StubbornFakeProcess(alive_after_start=True)
    process.start()

    supervisor._terminate_process_tree(process)

    assert process.terminated is True
    assert process.killed is True
    assert process.alive is False




def test_windows_taskkill_timeout_falls_back_to_terminate(monkeypatch):
    import subprocess
    from types import SimpleNamespace

    process = FakeProcess(alive_after_start=True)
    process.start()

    calls = []

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        raise subprocess.TimeoutExpired("taskkill", 8)

    monkeypatch.setattr(
        supervisor,
        "os",
        SimpleNamespace(name="nt"),
    )
    monkeypatch.setattr(supervisor.subprocess, "run", fake_run)

    supervisor._terminate_process_tree(process)

    assert len(calls) == 1
    assert calls[0][1]["timeout"] == 8
    assert process.terminated is True
    assert process.alive is False


class FakeEvent:
    def __init__(self):
        self.set_called = False
        self.wait_called = False

    def set(self):
        self.set_called = True

    def wait(self, timeout=None):
        self.wait_called = True
        return self.set_called


def _fake_context_event(self):
    self.event = FakeEvent()
    return self.event


FakeContext.Event = _fake_context_event
def test_worker_logs_connection_close_failure(
    monkeypatch,
    caplog,
):
    class CloseFailingConnection:
        def __init__(self):
            self.sent_messages = []

        def send(self, message):
            self.sent_messages.append(message)

        def close(self):
            raise OSError("simulated connection close failure")

    event = FakeEvent()
    event.set()

    connection = CloseFailingConnection()

    monkeypatch.setattr(
        supervisor,
        "discover_dom_elements",
        lambda **kwargs: {"status": "success"},
    )

    with caplog.at_level("ERROR"):
        supervisor._worker(
            connection,
            "http://localhost:8000",
            10000,
            event,
        )

    assert connection.sent_messages == [{
        "kind": "result",
        "result": {"status": "success"},
    }]

    assert any(
        "DOM discovery worker connection cleanup failed."
        in record.getMessage()
        for record in caplog.records
    )

@pytest.fixture(autouse=True)
def install_default_isolation_mocks(monkeypatch):
    from types import SimpleNamespace

    create_calls = []
    assignment_calls = []
    close_calls = []
    terminate_calls = []

    def fake_create_job_object(**kwargs):
        create_calls.append(kwargs)
        return "fake-job"

    def fake_assign_process_to_job(handle, process_id):
        assignment_calls.append((handle, process_id))

    def fake_close_job_object(handle):
        close_calls.append(handle)

    def fake_terminate_job_object(handle):
        terminate_calls.append(handle)

    monkeypatch.setattr(
        supervisor,
        "os",
        SimpleNamespace(name="nt"),
    )
    monkeypatch.setattr(
        supervisor,
        "create_job_object",
        fake_create_job_object,
    )
    monkeypatch.setattr(
        supervisor,
        "assign_process_to_job",
        fake_assign_process_to_job,
    )
    monkeypatch.setattr(
        supervisor,
        "close_job_object",
        fake_close_job_object,
    )
    monkeypatch.setattr(
        supervisor,
        "terminate_job_object",
        fake_terminate_job_object,
    )
    monkeypatch.setattr(
        supervisor.subprocess,
        "run",
        lambda *args, **kwargs: None,
    )

    return {
        "create_calls": create_calls,
        "assignment_calls": assignment_calls,
        "close_calls": close_calls,
        "terminate_calls": terminate_calls,
    }


def test_job_object_uses_configured_resource_limits(
    monkeypatch,
    install_default_isolation_mocks,
):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {"status": "success"},
        }
    )
    install_fake_context(monkeypatch, context)

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "success"

    expected_memory = (
        supervisor.EXECUTION_SETTINGS.memory_limit_mb
        * 1024
        * 1024
    )

    assert install_default_isolation_mocks["create_calls"] == [{
        "memory_limit_bytes": expected_memory,
        "cpu_rate_percent": (
            supervisor.EXECUTION_SETTINGS.cpu_rate_percent
        ),
        "active_process_limit": (
            supervisor.EXECUTION_SETTINGS.active_process_limit
        ),
    }]


def test_worker_is_assigned_before_authorization(
    monkeypatch,
    install_default_isolation_mocks,
):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {"status": "success"},
        }
    )
    install_fake_context(monkeypatch, context)

    def verify_assignment(handle, process_id):
        assert handle == "fake-job"
        assert process_id == context.process.pid
        assert context.event.set_called is False
        install_default_isolation_mocks["assignment_calls"].append(
            (handle, process_id)
        )

    monkeypatch.setattr(
        supervisor,
        "assign_process_to_job",
        verify_assignment,
    )

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "success"
    assert context.event.set_called is True
    assert len(
        install_default_isolation_mocks["assignment_calls"]
    ) == 1


def test_assignment_failure_does_not_authorize_worker(
    monkeypatch,
):
    context = FakeContext(alive_after_start=True)
    install_fake_context(monkeypatch, context)

    def fail_assignment(handle, process_id):
        raise OSError("simulated assignment failure")

    monkeypatch.setattr(
        supervisor,
        "assign_process_to_job",
        fail_assignment,
    )

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "error"
    assert "DOM discovery supervisor failed." in result["error_message"]
    assert context.event.set_called is False
    assert context.process.terminated is True


def test_job_object_creation_failure_prevents_worker_creation(
    monkeypatch,
):
    context = FakeContext()
    install_fake_context(monkeypatch, context)

    def fail_creation(**kwargs):
        raise OSError("simulated job creation failure")

    monkeypatch.setattr(
        supervisor,
        "create_job_object",
        fail_creation,
    )

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "error"
    assert "DOM discovery supervisor failed." in result["error_message"]
    assert context.process is None
    assert context.receive.closed is False
    assert context.send.closed is False


def test_non_windows_platform_rejects_before_worker_creation(
    monkeypatch,
):
    from types import SimpleNamespace

    context = FakeContext()

    monkeypatch.setattr(
        supervisor,
        "os",
        SimpleNamespace(name="posix"),
    )

    def unexpected_context_creation(method):
        pytest.fail("Multiprocessing context must not be created.")

    monkeypatch.setattr(
        supervisor.multiprocessing,
        "get_context",
        unexpected_context_creation,
    )

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "error"
    assert "isolation is not available" in result["error_message"]
    assert context.process is None


def test_job_object_cleanup_failure_overrides_successful_result(
    monkeypatch,
):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {"status": "success"},
        }
    )
    install_fake_context(monkeypatch, context)

    close_attempts = []

    def fail_close(handle):
        close_attempts.append(handle)
        raise OSError("simulated close failure")

    monkeypatch.setattr(
        supervisor,
        "close_job_object",
        fail_close,
    )

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "error"
    assert "Job Object cleanup failed" in result["error_message"]

    assert close_attempts == ["fake-job", "fake-job"]


def test_job_object_cleanup_failure_attempts_termination_and_retry(
    monkeypatch,
    install_default_isolation_mocks,
):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {"status": "success"},
        }
    )
    install_fake_context(monkeypatch, context)

    close_attempts = []

    def fail_first_close(handle):
        close_attempts.append(handle)
        if len(close_attempts) == 1:
            raise OSError("first close failed")

    monkeypatch.setattr(
        supervisor,
        "close_job_object",
        fail_first_close,
    )

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "error"
    assert len(close_attempts) == 2
    assert install_default_isolation_mocks["terminate_calls"] == [
        "fake-job"
    ]


    assert context.process.closed is True

def test_alive_worker_result_is_rejected_and_worker_is_terminated(
    monkeypatch,
    install_default_isolation_mocks,
):
    context = FakeContext(
        message={
            "kind": "result",
            "result": {"status": "success"},
        },
        alive_after_start=True,
    )
    install_fake_context(monkeypatch, context)

    result = supervisor.execute_dom_discovery_supervised(
        application_url="http://localhost:8000",
    )

    assert result["status"] == "error"
    assert result["error_message"] == (
        "DOM discovery worker did not exit after returning a result."
    )

    assert context.process.terminated is True
    assert context.process.closed is True
    assert context.receive.closed is True
    assert context.send.closed is True

    assert install_default_isolation_mocks["close_calls"] == [
        "fake-job"
    ]

