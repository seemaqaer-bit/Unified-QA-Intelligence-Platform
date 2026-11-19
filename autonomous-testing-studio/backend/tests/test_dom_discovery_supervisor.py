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
    assert "simulated startup failure" in result["error_message"]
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
