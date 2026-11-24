import logging
import multiprocessing
import os
import subprocess
import time

from backend.execution.config import EXECUTION_SETTINGS
from backend.execution.process_isolation import (
    process_started,
    process_is_alive,
    terminate_process_tree,
    cleanup_job_object,
)
from backend.execution.windows_job_object import (
    create_job_object,
    assign_process_to_job,
    close_job_object,
    terminate_job_object,
)
from backend.execution.playwright_runner import (
    MAX_EXECUTION_DURATION_MS,
    execute_playwright_steps,
)

logger = logging.getLogger(__name__)


def _worker(
    send_connection,
    start_event,
    application_url,
    execution_steps,
    timeout_ms,
):
    """Wait for parent authorization before starting Playwright."""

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

        result = execute_playwright_steps(
            application_url=application_url,
            execution_steps=execution_steps,
            timeout_ms=timeout_ms,
        )

        if not isinstance(result, dict):
            raise TypeError(
                "Playwright runner returned an invalid result."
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
        "screenshot_path": None,
        "trace_path": None,
        "evidence_suppressed_for_secrets": False,
    }


# Compatibility wrappers retained for existing tests and callers.
def _process_started(process):
    return process_started(process)


def _process_is_alive(process):
    return process_is_alive(process)


def _terminate_process_tree(process):
    return terminate_process_tree(
        process,
        os_module=os,
        subprocess_module=subprocess,
    )


def execute_playwright_supervised(
    application_url,
    execution_steps,
    timeout_ms=EXECUTION_SETTINGS.default_timeout_ms,
):
    started = time.perf_counter()
    timeout_seconds = MAX_EXECUTION_DURATION_MS / 1000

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
                "Browser execution is disabled: verified process "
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
                start_event,
                application_url,
                execution_steps,
                timeout_ms,
            ),
            daemon=False,
        )

        process.start()

        send_connection.close()
        send_connection = None

        # Assign worker before authorizing browser execution.
        assign_process_to_job(job_handle, process.pid)
        start_event.set()

        remaining_seconds = max(
            0,
            timeout_seconds - (time.perf_counter() - started),
        )

        if not receive_connection.poll(remaining_seconds):
            result = _failure_result(
                "timed_out",
                "Maximum execution duration exceeded. "
                "The browser worker was terminated.",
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
                    "Playwright worker did not exit within "
                    "the termination grace period.",
                    started,
                )

            elif not isinstance(message, dict):
                result = _failure_result(
                    "error",
                    "Playwright worker exited without returning a result.",
                    started,
                )

            elif message.get("kind") == "error":
                result = _failure_result(
                    "error",
                    message.get("error", "Playwright worker failed."),
                    started,
                )

            else:
                worker_result = message.get("result")

                if not isinstance(worker_result, dict):
                    result = _failure_result(
                        "error",
                        "Playwright worker returned an invalid result.",
                        started,
                    )
                else:
                    result = worker_result

    except Exception as exc:
        if (
            isinstance(exc, RuntimeError)
            and str(exc).startswith(
                "Browser execution is disabled:"
            )
        ):
            result = _failure_result(
                "error",
                "Browser execution is disabled: verified process "
                "isolation is not available on this platform.",
                started,
            )
        else:
            logger.exception(
                "Playwright execution supervisor failed."
            )
            result = _failure_result(
                "error",
                "Execution supervisor failed.",
                started,
            )

    
    finally:
        if job_handle is not None:
            errors, process_tree_fallback_attempted = (
                cleanup_job_object(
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
                "Playwright worker termination failed."
            )
            cleanup_errors.append("Worker termination failed.")

        if receive_connection is not None:
            try:
                receive_connection.close()
            except Exception:
                logger.exception(
                    "Playwright receive connection cleanup failed."
                )
                cleanup_errors.append(
                    "Receive connection cleanup failed."
                )

        if send_connection is not None:
            try:
                send_connection.close()
            except Exception:
                logger.exception(
                    "Playwright send connection cleanup failed."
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
                    "Playwright worker handle cleanup failed."
                )
                cleanup_errors.append(
                    "Worker handle cleanup failed."
                )


    if cleanup_errors:
        result = _failure_result(
            "error",
            "Execution cleanup failed: " + " | ".join(cleanup_errors),
            started,
        )

    if result is None:
        result = _failure_result(
            "error",
            "Execution supervisor did not produce a result.",
            started,
        )

    return result
