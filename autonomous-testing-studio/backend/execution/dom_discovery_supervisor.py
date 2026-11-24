import logging
import multiprocessing
import os
import subprocess
import time

from backend.execution import process_isolation
from backend.execution.config import EXECUTION_SETTINGS
from backend.execution.dom_discovery_runner import (
    MAX_DISCOVERY_DURATION_MS,
    discover_dom_elements,
)
from backend.execution.windows_job_object import (
    assign_process_to_job,
    close_job_object,
    create_job_object,
    terminate_job_object,
)

logger = logging.getLogger(__name__)


def _worker(send_connection, application_url, timeout_ms, start_event):
    """Run DOM discovery only after parent isolation authorization."""

    try:
        if not start_event.wait(
            timeout=(
                EXECUTION_SETTINGS
                .worker_authorization_timeout_seconds
            )
        ):
            raise RuntimeError(
                "Worker startup authorization timed out."
            )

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

    except Exception:
        logger.exception("DOM discovery worker failed.")

        try:
            send_connection.send({
                "kind": "error",
                "error": "DOM discovery worker failed.",
            })
        except Exception:
            logger.exception(
                "Failed to send DOM discovery worker error."
            )

    finally:
        try:
            send_connection.close()
        except Exception:
            logger.exception(
                "DOM discovery worker connection cleanup failed."
            )


def _failure_result(status, error_message, started):
    return {
        "status": status,
        "error_message": error_message,
        "duration_ms": int(
            (time.perf_counter() - started) * 1000
        ),
        "elements": [],
    }


# Compatibility wrappers retained for existing tests and callers.
def _process_started(process):
    return process_isolation.process_started(process)


def _process_is_alive(process):
    return process_isolation.process_is_alive(process)


def _terminate_process_tree(process):
    return process_isolation.terminate_process_tree(
        process,
        os_module=os,
        subprocess_module=subprocess,
    )


def execute_dom_discovery_supervised(
    application_url: str,
    timeout_ms: int = MAX_DISCOVERY_DURATION_MS,
) -> dict:
    """Execute DOM discovery under mandatory process isolation."""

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
    job_handle = None
    result = None
    cleanup_errors = []
    process_tree_fallback_attempted = False

    try:
        if os.name != "nt":
            raise RuntimeError(
                "DOM discovery is disabled: verified process "
                "isolation is not available on this platform."
            )

        context = multiprocessing.get_context("spawn")
        start_event = context.Event()

        memory_limit_bytes = (
            EXECUTION_SETTINGS.memory_limit_mb * 1024 * 1024
        )

        job_handle = create_job_object(
            memory_limit_bytes=memory_limit_bytes,
            cpu_rate_percent=EXECUTION_SETTINGS.cpu_rate_percent,
            active_process_limit=(
                EXECUTION_SETTINGS.active_process_limit
            ),
        )

        receive_connection, send_connection = context.Pipe(
            duplex=False
        )

        process = context.Process(
            target=_worker,
            args=(
                send_connection,
                application_url,
                timeout_ms,
                start_event,
            ),
            daemon=False,
        )

        process.start()

        send_connection.close()
        send_connection = None

        # Browser execution is authorized only after assignment.
        assign_process_to_job(job_handle, process.pid)
        start_event.set()

        remaining_seconds = max(
            0,
            (timeout_ms / 1000)
            - (time.perf_counter() - started),
        )

        if not receive_connection.poll(remaining_seconds):
            result = _failure_result(
                "timed_out",
                "Maximum DOM discovery duration exceeded. "
                "The discovery worker was terminated.",
                started,
            )
        else:
            try:
                message = receive_connection.recv()
            except EOFError:
                message = None

            process.join(
                timeout=(
                    EXECUTION_SETTINGS
                    .process_terminate_grace_seconds
                )
            )
            if _process_is_alive(process):
                result = _failure_result(
                    "error",
                    "DOM discovery worker did not exit after returning a result.",
                    started,
                )

            elif not isinstance(message, dict):
                result = _failure_result(
                    "error",
                    "DOM discovery worker exited without returning a result.",
                    started,
                )

            elif message.get("kind") == "error":
                result = _failure_result(
                    "error",
                    message.get("error", "DOM discovery worker failed."),
                    started,
                )

            else:
                worker_result = message.get("result")

                if not isinstance(worker_result, dict):
                    result = _failure_result(
                        "error",
                        "DOM discovery worker returned an invalid result.",
                        started,
                    )
                else:
                    result = worker_result

    except Exception as exc:
        if (
            isinstance(exc, RuntimeError)
            and str(exc).startswith(
                "DOM discovery is disabled:"
            )
        ):
            result = _failure_result(
                "error",
                "DOM discovery is disabled: verified process "
                "isolation is not available on this platform.",
                started,
            )
        else:
            logger.exception(
                "DOM discovery supervisor failed."
            )
            result = _failure_result(
                "error",
                "DOM discovery supervisor failed.",
                started,
            )

    finally:
        if job_handle is not None:
            errors, process_tree_fallback_attempted = (
                process_isolation.cleanup_job_object(
                    job_handle=job_handle,
                    process=process,
                    close_job_object=close_job_object,
                    terminate_job_object=terminate_job_object,
                    terminate_process_tree=_terminate_process_tree,
                )
            )
            cleanup_errors.extend(errors)

        try:
            if (
                _process_is_alive(process)
                and not process_tree_fallback_attempted
            ):
                _terminate_process_tree(process)
        except Exception:
            logger.exception(
                "DOM discovery worker termination failed."
            )
            cleanup_errors.append("Worker termination failed.")

        if receive_connection is not None:
            try:
                receive_connection.close()
            except Exception:
                logger.exception(
                    "DOM discovery receive connection cleanup failed."
                )
                cleanup_errors.append(
                    "Receive connection cleanup failed."
                )

        if send_connection is not None:
            try:
                send_connection.close()
            except Exception:
                logger.exception(
                    "DOM discovery send connection cleanup failed."
                )
                cleanup_errors.append(
                    "Send connection cleanup failed."
                )

        if process is not None:
            try:
                if (
                    _process_started(process)
                    and not _process_is_alive(process)
                ):
                    process.close()
            except (ValueError, OSError, AssertionError):
                logger.exception(
                    "DOM discovery worker handle cleanup failed."
                )
                cleanup_errors.append(
                    "Worker handle cleanup failed."
                )

    if cleanup_errors:
        result = _failure_result(
            "error",
            "DOM discovery cleanup failed: "
            + " | ".join(cleanup_errors),
            started,
        )

    if result is None:
        result = _failure_result(
            "error",
            "DOM discovery supervisor did not produce a result.",
            started,
        )

    return result
