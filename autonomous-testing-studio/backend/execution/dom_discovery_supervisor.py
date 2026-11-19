import multiprocessing
import os
import subprocess
import time

from backend.execution.dom_discovery_runner import (
    MAX_DISCOVERY_DURATION_MS,
    discover_dom_elements,
)


def _worker(send_connection, application_url, timeout_ms):
    """Run DOM discovery in an isolated child process."""

    try:
        result = discover_dom_elements(
            application_url=application_url,
            timeout_ms=timeout_ms,
        )

        if not isinstance(result, dict):
            raise TypeError(
                "DOM discovery runner returned an invalid result."
            )

        send_connection.send({
            "kind": "result",
            "result": result,
        })

    except BaseException as exc:
        try:
            send_connection.send({
                "kind": "error",
                "error": f"{type(exc).__name__}: {exc}",
            })
        except Exception:
            pass

    finally:
        send_connection.close()


def _failure_result(status, error_message, started):
    return {
        "status": status,
        "error_message": error_message,
        "duration_ms": int(
            (time.perf_counter() - started) * 1000
        ),
        "elements": [],
    }


def _process_started(process):
    """Safely check whether a multiprocessing process was started."""

    if process is None:
        return False

    try:
        return process.pid is not None
    except (AssertionError, ValueError):
        return False


def _process_is_alive(process):
    """Check process state without failing for an unstarted process."""

    if not _process_started(process):
        return False

    try:
        return process.is_alive()
    except (AssertionError, ValueError):
        return False


def _terminate_process_tree(process):
    """Terminate the worker and its browser descendants."""

    if not _process_started(process):
        return

    if os.name == "nt":
        try:
            subprocess.run(
                [
                    "taskkill",
                    "/PID",
                    str(process.pid),
                    "/T",
                    "/F",
                ],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass

    if _process_is_alive(process):
        process.terminate()
        process.join(timeout=2)

    if _process_is_alive(process):
        process.kill()
        process.join(timeout=2)


def execute_dom_discovery_supervised(
    application_url: str,
    timeout_ms: int = MAX_DISCOVERY_DURATION_MS,
) -> dict:
    """
    Execute DOM discovery in an isolated child process.

    The parent process enforces the overall discovery deadline.
    Existing DOM discovery runner remains unchanged.
    """

    started = time.perf_counter()

    if (
        not isinstance(timeout_ms, int)
        or isinstance(timeout_ms, bool)
        or timeout_ms <= 0
    ):
        return _failure_result(
            "error",
            "Invalid discovery timeout.",
            started,
        )

    timeout_ms = min(
        timeout_ms,
        MAX_DISCOVERY_DURATION_MS,
    )

    process = None
    receive_connection = None
    send_connection = None

    try:
        context = multiprocessing.get_context("spawn")

        receive_connection, send_connection = context.Pipe(
            duplex=False
        )

        process = context.Process(
            target=_worker,
            args=(
                send_connection,
                application_url,
                timeout_ms,
            ),
            daemon=False,
        )

        process.start()

        # The parent must not retain the worker's sending end.
        send_connection.close()
        send_connection = None

        remaining_seconds = max(
            0,
            (timeout_ms / 1000)
            - (time.perf_counter() - started),
        )

        if not receive_connection.poll(remaining_seconds):
            _terminate_process_tree(process)

            return _failure_result(
                "timed_out",
                "Maximum DOM discovery duration exceeded. "
                "The discovery worker was terminated.",
                started,
            )

        try:
            message = receive_connection.recv()
        except EOFError:
            message = None

        # Allow the worker to finish its process shutdown.
        process.join(timeout=2)

        if _process_is_alive(process):
            _terminate_process_tree(process)

        if not isinstance(message, dict):
            return _failure_result(
                "error",
                "DOM discovery worker exited without returning a result.",
                started,
            )

        if message.get("kind") == "error":
            return _failure_result(
                "error",
                message.get("error", "DOM discovery worker failed."),
                started,
            )

        result = message.get("result")

        if not isinstance(result, dict):
            return _failure_result(
                "error",
                "DOM discovery worker returned an invalid result.",
                started,
            )

        return result

    except Exception as exc:
        if _process_is_alive(process):
            _terminate_process_tree(process)

        return _failure_result(
            "error",
            f"DOM discovery supervisor error: "
            f"{type(exc).__name__}: {exc}",
            started,
        )

    finally:
        if _process_is_alive(process):
            _terminate_process_tree(process)

        if receive_connection is not None:
            receive_connection.close()

        if send_connection is not None:
            send_connection.close()

        if process is not None:
            try:
                if (
                    _process_started(process)
                    and not _process_is_alive(process)
                ):
                    process.close()
            except (ValueError, OSError, AssertionError):
                pass
