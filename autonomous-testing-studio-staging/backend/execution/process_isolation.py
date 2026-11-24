
import logging
import os
import subprocess

from backend.execution.config import EXECUTION_SETTINGS


logger = logging.getLogger(__name__)


def process_started(process):
    """Safely determine whether a multiprocessing process was started."""
    if process is None:
        return False

    try:
        return process.pid is not None
    except (AssertionError, ValueError):
        return False


def process_is_alive(process):
    """Check process state without failing for an unstarted process."""
    if not process_started(process):
        return False

    try:
        return process.is_alive()
    except (AssertionError, ValueError):
        return False


def terminate_process_tree(
    process,
    os_module=os,
    subprocess_module=subprocess,
):
    """Terminate a worker and verify that it has exited."""

    if not process_started(process):
        return

    grace_seconds = (
        EXECUTION_SETTINGS.process_terminate_grace_seconds
    )

    if os_module.name == "nt" and process_is_alive(process):
        try:
            subprocess_module.run(
                [
                    "taskkill",
                    "/PID",
                    str(process.pid),
                    "/T",
                    "/F",
                ],
                capture_output=True,
                text=True,
                timeout=(
                    EXECUTION_SETTINGS.windows_taskkill_timeout_seconds
                ),
                check=False,
            )
        except (
            OSError,
            subprocess_module.TimeoutExpired,
        ):
            pass

    if process_is_alive(process):
        process.terminate()
        process.join(timeout=grace_seconds)

    if process_is_alive(process):
        process.kill()
        process.join(timeout=grace_seconds)

    if process_is_alive(process):
        raise RuntimeError(
            "Worker process remained alive after terminate "
            "and kill attempts."
        )


def cleanup_job_object(
    job_handle,
    process,
    close_job_object,
    terminate_job_object,
    terminate_process_tree,
):
    """
    Close a Job Object and apply termination fallbacks if closing fails.

    Returns sanitized cleanup error messages and whether process-tree
    fallback was attempted.
    """

    errors = []
    process_tree_fallback_attempted = False

    if job_handle is None:
        return errors, process_tree_fallback_attempted

    try:
        close_job_object(job_handle)
    except Exception:
        logger.exception("Job Object cleanup failed.")
        errors.append("Job Object cleanup failed.")

        try:
            terminate_job_object(job_handle)
        except Exception:
            logger.exception("Job Object termination fallback failed.")
            errors.append("Job Object termination fallback failed.")

        try:
            process_tree_fallback_attempted = True
            terminate_process_tree(process)
        except Exception:
            logger.exception("Process-tree fallback failed.")
            errors.append("Process-tree fallback failed.")

        try:
            close_job_object(job_handle)
        except Exception:
            logger.exception("Job Object handle close retry failed.")
            errors.append("Job Object handle close retry failed.")

    return errors, process_tree_fallback_attempted
