r"""
________________________________________________________________________
|                                                                      |
|               $$$$$$\  $$$$$$$\  $$$$$$$$\  $$$$$$\                  |
|              $$  __$$\ $$  __$$\ $$  _____|$$  __$$\                 |
|              $$ /  $$ |$$ |  $$ |$$ |      $$ /  \__|                |
|              $$$$$$$$ |$$$$$$$  |$$$$$\    \$$$$$$\                  |
|              $$  __$$ |$$  __$$< $$  __|    \____$$\                 |
|              $$ |  $$ |$$ |  $$ |$$ |      $$\   $$ |                |
|              $$ |  $$ |$$ |  $$ |$$$$$$$$\ \$$$$$$  |                |
|              \__|  \__|\__|  \__|\________| \______/                 |
|                                                                      |
|              Automated Rapid Embedded Simulation (c)                 |
|______________________________________________________________________|

Copyright 2026 olympus-tools contributors. Third-party licenses are
listed in THIRD_PARTY_LICENSES.txt, shipped with every release archive.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License:

    https://github.com/olympus-tools/ARES/blob/master/LICENSE
"""

from __future__ import annotations

import builtins
import logging
import multiprocessing
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ares.interface.data.ares_signal import AresSignal
from ares.interface.parameter.ares_parameter import AresParameter
from ares.plugins.simunit.sim_library import validate_library
from ares.pydantic_models.datadictionary_model import DataDictionaryModel
from ares.utils.typechecked_dev import typechecked_dev as typechecked


@dataclass(frozen=True)
class WorkerRequest:
    """Description of one isolated simulation-unit worker invocation.

    Args:
        action (Literal["validate", "run"]): Worker task.
        file_path (Path): Shared library of the simulation unit.
        dd_path (Path): Data dictionary path used for error context.
        dd (DataDictionaryModel): Already validated data dictionary.
        source_name (str | None): Simulation unit source name.
        use_c_runner (bool): Whether the C simulation runner should be used.
        data (list[AresSignal] | None): Input signals for a simulation run.
        parameters (list[AresParameter] | None): Input parameters for a run.
        log_level (int): Lowest log level forwarded to the parent process.
    """

    action: Literal["validate", "run"]
    file_path: Path
    dd_path: Path
    dd: DataDictionaryModel
    source_name: str | None = None
    use_c_runner: bool = False
    data: list[AresSignal] | None = None
    parameters: list[AresParameter] | None = None
    log_level: int = logging.INFO


class _PipeLogHandler(logging.Handler):
    """Forwards log records from a worker process over a multiprocessing connection.

    Args:
        connection: Send-only end of the parent/worker pipe.
    """

    @typechecked
    def __init__(self, connection: Any):
        super().__init__()
        self._connection = connection
        self._enabled = True

    def emit(self, record: logging.LogRecord):
        """Sends a serialized log record; stops forwarding when the pipe is closed.

        Args:
            record (logging.LogRecord): Log record created in the worker process.
        """
        if not self._enabled:
            return
        try:
            exc_text = record.exc_text
            if record.exc_info and not exc_text:
                exc_text = logging.Formatter().formatException(record.exc_info)
            payload = {
                "name": record.name,
                "levelno": record.levelno,
                "pathname": record.pathname,
                "lineno": record.lineno,
                "funcName": record.funcName,
                "message": record.getMessage(),
                "exc_text": exc_text,
                "created": record.created,
            }
            self._connection.send(("log", payload))
        except (BrokenPipeError, EOFError, OSError, ValueError):
            self._enabled = False


@typechecked
def _configure_child_logging(connection: Any, log_level: int):
    """Replaces all handlers in a worker process with a forwarding handler.

    Child loggers must not write to the parent's Rich console or rotating log files
    themselves; the parent re-emits forwarded records through its own loggers.

    Args:
        connection: Send-only end of the parent/worker pipe.
        log_level (int): Root log level copied from the parent process.
    """
    root_logger = logging.getLogger()
    all_loggers = [root_logger]
    all_loggers.extend(
        existing
        for existing in logging.Logger.manager.loggerDict.values()
        if isinstance(existing, logging.Logger)
    )
    for existing_logger in all_loggers:
        existing_logger.handlers.clear()
        if existing_logger is not root_logger:
            existing_logger.propagate = True
    root_logger.handlers = [_PipeLogHandler(connection)]
    root_logger.setLevel(log_level)


@typechecked
def _worker_main(connection: Any, request: WorkerRequest):
    """Runs one simulation-unit task in a fresh child process.

    The child terminates after the task, so all process memory, static variables,
    C++ unique symbols and loaded libraries are released by the operating system.

    Args:
        connection: Send-only end of the parent/worker pipe.
        request (WorkerRequest): Task description and payload.
    """
    try:
        if request.action == "validate":
            _configure_child_logging(connection, request.log_level)
            validate_library(request.file_path, request.dd)
            connection.send(("result", None))
            return

        _configure_child_logging(connection, request.log_level)
        # Import lazily because simunit imports this module at module level; the
        # parent process imports simunit first, while a spawned worker imports
        # sim_process first to unpickle the worker target.
        from ares.plugins.simunit.simunit import SimUnit

        sim_unit = SimUnit._load_execution_unit(
            file_path=request.file_path,
            dd_path=request.dd_path,
            dd=request.dd,
            source_name=request.source_name,
            use_c_runner=request.use_c_runner,
        )
        result = sim_unit._run_local(
            data=request.data,
            parameters=request.parameters,
            progress_callback=lambda step_idx: connection.send(("progress", step_idx)),
        )
        connection.send(("result", result))
    except Exception as error:  # noqa: BLE001
        # This is the worker boundary: every failure must be reported to the
        # parent instead of silently becoming an unexpected process exit.
        connection.send(("error", type(error).__name__, str(error)))
    finally:
        connection.close()


@typechecked
def _recreate_exception(type_name: str, message: str) -> Exception:
    """Recreates an exception raised in the child so the parent can propagate it.

    Args:
        type_name (str): Exception class name reported by the child.
        message (str): Exception message reported by the child.

    Returns:
        Exception: Exception with the original built-in type when available.
    """
    exception_type = getattr(builtins, type_name, None)
    if (
        isinstance(exception_type, type)
        and issubclass(exception_type, Exception)
        and exception_type not in {SystemExit, KeyboardInterrupt}
    ):
        return exception_type(message)
    return RuntimeError(f"{type_name}: {message}")


@typechecked
def run_worker(
    request: WorkerRequest,
    on_progress: Callable[[int], None] | None = None,
    on_log: Callable[[dict[str, Any]], None] | None = None,
) -> Any:
    """Runs one task in a fresh spawned process and collects its protocol messages.

    Args:
        request (WorkerRequest): Task description and payload.
        on_progress (Callable[[int], None] | None): Receives 10% boundary step indices.
        on_log (Callable[[dict[str, Any]], None] | None): Receives serialized log records.

    Returns:
        Any: Result sent by the worker process (`None` for validation).
    """
    context = multiprocessing.get_context("spawn")
    parent_connection, child_connection = context.Pipe(duplex=False)
    process = context.Process(
        target=_worker_main,
        args=(child_connection, request),
        name="ares-simunit-worker",
    )
    try:
        process.start()
        child_connection.close()
        while True:
            try:
                message = parent_connection.recv()
            except EOFError:
                process.join()
                raise RuntimeError(
                    "Simulation unit worker process terminated unexpectedly "
                    f"(exit code {process.exitcode})."
                ) from None
            kind = message[0]
            if kind == "log":
                if on_log is not None:
                    on_log(message[1])
            elif kind == "progress":
                if on_progress is not None:
                    on_progress(message[1])
            elif kind == "result":
                process.join()
                return message[1]
            elif kind == "error":
                _, type_name, error_message = message
                raise _recreate_exception(type_name, error_message)
            else:
                raise RuntimeError(f"Unknown worker message type: {kind!r}.")
    finally:
        parent_connection.close()
        if process.pid is not None:
            process.join()


@typechecked
def emit_forwarded_log(
    fallback_logger: logging.Logger,
    record_data: dict[str, Any],
):
    """Re-emits a log record received from a worker through the parent logging setup.

    Args:
        fallback_logger (logging.Logger): Parent module logger used when no logger exists.
        record_data (dict[str, Any]): Serialized record sent by the worker.
    """
    candidate = logging.Logger.manager.loggerDict.get(record_data["name"])
    target_logger = (
        candidate if isinstance(candidate, logging.Logger) else fallback_logger
    )
    record = logging.LogRecord(
        name=record_data["name"],
        level=record_data["levelno"],
        pathname=record_data["pathname"],
        lineno=record_data["lineno"],
        msg=record_data["message"],
        args=(),
        exc_info=None,
        func=record_data["funcName"],
    )
    record.created = record_data["created"]
    record.msecs = (record.created - int(record.created)) * 1000
    record.exc_text = record_data.get("exc_text")
    if record.levelno >= target_logger.getEffectiveLevel():
        target_logger.handle(record)
