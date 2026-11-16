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

    def Pipe(self, duplex=False):
        assert duplex is False
        return self.receive, self.send

    def Process(self, target, args, daemon=False):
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
    assert "simulated startup failure" in result["error_message"]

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