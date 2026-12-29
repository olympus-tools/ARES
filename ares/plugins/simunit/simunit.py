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

import copy
import ctypes
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Literal, NamedTuple, TypeVar

import numpy as np
from pydantic import ValidationError

from ares.interface.data.ares_data_interface import AresDataInterface
from ares.interface.data.ares_signal import AresSignal
from ares.interface.parameter.ares_parameter import AresParameter
from ares.interface.parameter.ares_parameter_interface import AresParamInterface
from ares.plugins.simunit.sim_interface import SignalBinding, SimulationRunner
from ares.plugins.simunit.sim_library import (
    CTYPES,
    load_library,
    setup_c_interface,
    setup_sim_functions,
)
from ares.plugins.simunit.sim_process import (
    WorkerRequest,
    emit_forwarded_log,
    run_worker,
)
from ares.pydantic_models.datadictionary_model import (
    DataDictionaryModel,
    InModel,
    InoutModel,
    OutModel,
    ParameterModel,
    SignalElement,
)
from ares.pydantic_models.workflow_model import SimUnitElement
from ares.utils.decorators import error_msg
from ares.utils.logger import create_logger
from ares.utils.progress import AresProgress
from ares.utils.typechecked_dev import typechecked_dev as typechecked

logger = create_logger(name=__name__)

AresBaseType = TypeVar("AresBaseType", AresSignal, AresParameter)


class DataTypeMapping(NamedTuple):
    """C type and NumPy dtype that represent one Data Dictionary datatype.

    Args:
        ctype (type): ctypes type used to access the simulation unit global.
        np_dtype (type[np.generic]): NumPy dtype used for ARES signal/parameter values.
    """

    ctype: type
    np_dtype: type[np.generic]


class _MappingResolution(NamedTuple):
    """Outcome of resolving a DD element against the provided source elements.

    Args:
        kind (Literal["source", "constant"]): Whether the element comes from the source
            (original name or string alias) or is a constant alternative.
        value (Any): The source element for 'source', the constant for 'constant'.
    """

    kind: Literal["source", "constant"]
    value: Any


@dataclass(frozen=True)
class MappedSignals:
    """Signals mapped onto the Data Dictionary and the labels that are static.

    Args:
        signals (dict[str, AresSignal]): Mapped input signals keyed by DD label.
        static_labels (set[str]): Labels whose value is a constant/default and
            therefore identical for every time step.
    """

    signals: dict[str, AresSignal]
    static_labels: set[str]


def _progress_boundaries(time_steps: int) -> list[int]:
    """Calculates the step indices at which 10% progress boundaries are reached.

    Args:
        time_steps (int): Total number of simulation steps.

    Returns:
        list[int]: Eleven step indices mirroring the C runner's rounding.
    """
    return [int(i * (time_steps - 1) / 10 + 0.5) for i in range(11)]


class _ProgressNotifier:
    """Reports 10% boundary step indices from a worker process to the parent."""

    def __init__(self, time_steps: int, callback: Callable[[int], None]):
        """Initializes the notifier.

        Args:
            time_steps (int): Total number of simulation steps.
            callback (Callable[[int], None]): Receives the boundary step index.
        """
        self._indices = _progress_boundaries(time_steps)
        self._step = 0
        self._completed = 0
        self._callback = callback

    def advance(self):
        """Advances by one step and reports completed progress boundaries."""
        step_idx = self._completed
        self._completed += 1
        self._report(step_idx)

    def advance_to(self, step_idx: int):
        """Advances up to a completed step index and reports boundaries.

        Args:
            step_idx (int): Zero-based index of the step that just completed.
        """
        self._completed = max(self._completed, step_idx + 1)
        self._report(step_idx)

    def finish(self):
        """Does nothing; the parent completes its progress bar after the worker exits."""

    def _report(self, step_idx: int):
        """Sends the step index when a 10% boundary is reached.

        Args:
            step_idx (int): Zero-based index of the step that just completed.
        """
        if self._step >= len(self._indices) or step_idx < self._indices[self._step]:
            return
        self._callback(step_idx)
        self._step += 1


class _StepProgress:
    """Tracks progress-bar updates and 10% log messages for both run paths.

    Runs in the parent process while the simulation executes in a fresh worker process.

    Only meant to be used inside 'simunit.py'.
    """

    def __init__(
        self,
        progress: AresProgress,
        time_steps: int,
        timestamps: np.ndarray,
    ):
        """Initializes the progress tracker.

        Args:
            progress (AresProgress): Progress bar to advance.
            time_steps (int): Total number of simulation steps.
            timestamps (np.ndarray): Timestamps used for the speedup hint;
                                    a single zero when no input data was provided.
        """
        self._progress = progress
        self._time_steps = time_steps
        self._indices = _progress_boundaries(time_steps)
        self._step = 0
        self._completed = 0
        self._timestamps = timestamps
        self._time_real_start = time.perf_counter()
        self._time_sim_start = float(timestamps[0])

    def advance(self):
        """Advances the progress bar by one step and reports 10% boundaries."""
        self.advance_to(self._completed)

    def advance_to(self, step_idx: int):
        """Advances the progress bar up to 'step_idx'.

        Args:
            step_idx (int): Zero-based index of the step that just completed.
        """
        self._advance(step_idx + 1 - self._completed)
        self._report(step_idx)

    def finish(self):
        """Completes the progress bar when the native runner skipped callbacks."""
        self._advance(self._time_steps - self._completed)

    def _advance(self, steps: int):
        """Moves the progress bar forward; non-positive amounts are ignored.

        Args:
            steps (int): Number of steps to add to the completed count.
        """
        if steps > 0:
            self._completed += steps
            self._progress.advance(steps)

    def _report(self, step_idx: int):
        """Logs a 10% boundary message when the step index reaches one.

        Necessary to report progress back from processes outside of ares (e.g. c-simulation).

        Args:
            step_idx (int): Zero-based index of the step that just completed.
        """
        if self._step >= len(self._indices) or step_idx < self._indices[self._step]:
            return
        time_real_elapsed = time.perf_counter() - self._time_real_start
        time_sim_elapsed = float(self._timestamps[step_idx]) - self._time_sim_start
        time_speedup_hint = (
            f" - speedup factor {time_sim_elapsed / time_real_elapsed:.1f}"
            if time_real_elapsed > 0 and time_sim_elapsed > 0
            else ""
        )
        logger.info(f"Simulation progress: {self._step * 10}%{time_speedup_hint}")
        self._step += 1
        self._time_real_start = time.perf_counter()
        self._time_sim_start = float(self._timestamps[step_idx])


class SimUnit:
    """Wrapper for a C shared library simulation unit that manages the full simulation lifecycle.

    Loads and validates the Data Dictionary and provides methods to run the simulation over
    a sequence of time steps. Every run executes in a fresh spawned process, so C/C++
    globals, unique symbols and dependency state cannot leak between runs or simulation
    units. The library is never loaded in the parent process.
    """

    DATATYPES: ClassVar[dict[str, DataTypeMapping]] = {
        "float": DataTypeMapping(CTYPES["float"], np.float32),
        "double": DataTypeMapping(CTYPES["double"], np.float64),
        "bool": DataTypeMapping(CTYPES["bool"], np.bool_),
        "int8": DataTypeMapping(CTYPES["int8"], np.int8),
        "int16": DataTypeMapping(CTYPES["int16"], np.int16),
        "int32": DataTypeMapping(CTYPES["int32"], np.int32),
        "int64": DataTypeMapping(CTYPES["int64"], np.int64),
        "uint8": DataTypeMapping(CTYPES["uint8"], np.uint8),
        "uint16": DataTypeMapping(CTYPES["uint16"], np.uint16),
        "uint32": DataTypeMapping(CTYPES["uint32"], np.uint32),
        "uint64": DataTypeMapping(CTYPES["uint64"], np.uint64),
    }

    @typechecked
    def __init__(
        self,
        file_path: Path,
        dd_path: Path,
        source_name: str | None = None,
    ):
        """Initializes the simulation unit and sets up all required simulation parameters.

        This constructor performs the following steps:
        - Loads and validates the Data Dictionary (DD) from a JSON file
        - Selects and prepares the C simulation runner
        - Validates the library in a short-lived child process
        - Stores all configuration parameters as instance variables

        Args:
            file_path (Path): Path to the shared library file (.so, .dll, .dylib).
            dd_path (Path): Path to the Data Dictionary JSON file.
            source_name (str | None): Optional name of the simulation unit source, used for logging and traceability.
        """

        self.file_path: Path = file_path
        self.dd_path: Path = dd_path
        self.source_name: str | None = source_name
        self._sim_functions_init: list[Any] = []
        self._sim_functions_cyclical: list[Any] = []
        self._sim_runner: SimulationRunner | None = SimulationRunner.load()
        self._dd: DataDictionaryModel = self._load_and_validate_dd(dd_path=dd_path)
        self._library: ctypes.CDLL | None = None
        self._dll_interface: dict[str, Any] = {}
        self._validate_library()

    @classmethod
    @typechecked
    def _load_execution_unit(
        cls,
        file_path: Path,
        dd_path: Path,
        dd: DataDictionaryModel | None,
        source_name: str | None,
        use_c_runner: bool,
    ) -> "SimUnit":
        """Builds an in-process execution unit with its library loaded.

        Only used inside a child process (and by tests of the local execution helpers).

        Args:
            file_path (Path): Path to the shared library file.
            dd_path (Path): Path to the Data Dictionary JSON file.
            dd (DataDictionaryModel | None): Already validated data dictionary.
            source_name (str | None): Simulation unit source name.
            use_c_runner (bool): Whether the C simulation runner should be loaded.

        Returns:
            SimUnit: Instance with library and functions bound.
        """
        instance = cls.__new__(cls)
        instance.file_path = file_path
        instance.dd_path = dd_path
        instance.source_name = source_name
        instance._sim_functions_init = []
        instance._sim_functions_cyclical = []
        instance._sim_runner = SimulationRunner.load() if use_c_runner else None
        instance._dd = dd if dd is not None else instance._load_and_validate_dd(dd_path)
        instance._library = instance._load_library()
        instance._dll_interface = instance._setup_c_interface()
        instance._setup_sim_function()
        return instance

    @typechecked
    def _worker_request(
        self,
        action: Literal["validate", "run"],
        data: list[AresSignal] | None = None,
        parameters: list[AresParameter] | None = None,
    ) -> WorkerRequest:
        """Creates the request sent to a fresh worker process.

        Args:
            action (Literal["validate", "run"]): Worker task.
            data (list[AresSignal] | None): Input signals for a simulation run.
            parameters (list[AresParameter] | None): Input parameters for a run.

        Returns:
            WorkerRequest: Picklable worker request.
        """
        return WorkerRequest(
            action=action,
            file_path=self.file_path,
            dd_path=self.dd_path,
            dd=self._dd,
            source_name=self.source_name,
            use_c_runner=self._sim_runner is not None,
            data=data,
            parameters=parameters,
            log_level=logger.getEffectiveLevel(),
        )

    def _forward_log(self, record_data: dict[str, Any]):
        """Re-emits a log record forwarded from a worker process.

        Args:
            record_data (dict[str, Any]): Serialized log record.
        """
        emit_forwarded_log(logger, record_data)

    def _validate_library(self):
        """Validates the library and its symbols in a short-lived child process."""
        run_worker(
            self._worker_request(action="validate"),
            on_log=self._forward_log,
        )

    @error_msg(
        exception_msg="Unexpected error loading data dictionary json-file.",
        exception_map={
            FileNotFoundError: "Data dictionary file not found",
            json.JSONDecodeError: "Error parsing data dictionary JSON file",
            ValidationError: "Validation error for data dictionary",
        },
        log=logger,
        instance_el=["dd_path"],
    )
    @typechecked
    def _load_and_validate_dd(self, dd_path: Path) -> DataDictionaryModel:
        """Loads the Data Dictionary from a JSON file and validates its structure using Pydantic.

        If the file cannot be found or parsed, or if validation fails, an error is
        logged and `None` is returned.

        Args:
            dd_path (Path): The path to the Data Dictionary JSON file.

        Returns:
            DataDictionaryModel: The loaded and validated Data Dictionary as a Pydantic
                object.
        """
        with open(dd_path, "r", encoding="utf-8") as file:
            dd_data = json.load(file)

        dd = DataDictionaryModel.model_validate(dd_data)
        logger.info(
            f"Data dictionary '{dd_path}' successfully loaded and validated.",
        )
        return dd

    @error_msg(
        exception_msg="Unexpected error during loading library.",
        exception_map={OSError: "Error loading shared library."},
        log=logger,
        instance_el=["file_path"],
    )
    @typechecked
    def _load_library(self) -> ctypes.CDLL:
        """Loads a shared library file using `ctypes`.

        This makes the symbols (variables and functions) from the C library accessible in Python.

        Returns:
            ctypes.CDLL: The loaded `ctypes.CDLL` object.
        """
        return load_library(self.file_path)

    @error_msg(
        exception_msg="Unexpected error during setting up C interface.",
        log=logger,
        instance_el=["file_path", "dd_path"],
    )
    @typechecked
    def _setup_c_interface(self) -> dict[str, Any]:
        """Maps global variables defined in the Data Dictionary to their corresponding ctypes objects.

        This process involves translating the datatype and size information from the DD into
        `ctypes` types and mapping them to the DLL's global variables. Every variable
        declared in the DD must exist in the library.

        Returns:
            dict[str, Any]: A dictionary where keys are the variable names from the DD and values
                are the `ctypes` objects mapped to the DLL's global variables. Empty when the
                DD declares neither signals nor parameters.
        """
        return setup_c_interface(self._library, self._dd, self.file_path)

    @error_msg(
        exception_msg="An unexpected error occurred while setting up ares simulation function.",
        exception_map={
            AttributeError: "Ares simulation function not found in library."
        },
        log=logger,
        instance_el=["file_path", "dd_path"],
    )
    @typechecked
    def _setup_sim_function(self):
        """Configures initialization and cyclical simulation functions from the shared library.

        Reads the execution_order from the Data Dictionary and sets up function lists for
        initialization and cyclical execution phases. If no execution_order is defined,
        defaults to using 'ares_simunit' as the cyclical function.

        For each function, it sets the argument types (`argtypes`) and return type (`restype`)
        to ensure correct function calls via `ctypes`.
        """
        (
            self._sim_functions_init,
            self._sim_functions_cyclical,
        ) = setup_sim_functions(self._library, self._dd, self.file_path)

    @error_msg(
        exception_msg="An unexpected error occurred during execution of ares simulation.",
        log=logger,
        instance_el=["file_path", "dd_path"],
    )
    @typechecked
    def run(
        self, data: list[AresSignal] | None, parameters: list[AresParameter] | None
    ) -> list[AresSignal] | None:
        """Executes the main simulation function over multiple time steps.

        Each call runs in a fresh spawned process, so the library starts with initial
        values and no C/C++ state can leak between runs. The stepping inside the worker
        is done by one of two runners:
        - c-runner:         data handling is done in C (fast, compiler is mandatory)
        - python-runner:    data handling is done in python (slower, compiler not mandatory)

        Args:
            data (list[AresSignal] | None): List of AresSignal objects containing input signals with timestamps,
                or None if no input data is available.
            parameters (list[AresParameter] | None): List of AresParameter objects containing simulation parameters,
                or None if no parameters are available.

        Returns:
            list[AresSignal] | None: List of AresSignal objects containing output signals for all
                time steps.
        """
        logger.info("Starting ares simulation...")

        if data:
            timestamps = np.array(data[0].timestamps, dtype=np.float32)
        else:
            timestamps = np.zeros((1,), dtype=np.float32)
        time_steps = len(timestamps)

        request = self._worker_request(action="run", data=data, parameters=parameters)
        with AresProgress(
            "Simulation Progress", total=time_steps, percentage=True
        ) as progress:
            step_progress = _StepProgress(
                progress=progress,
                time_steps=time_steps,
                timestamps=timestamps,
            )
            result = run_worker(
                request,
                on_progress=step_progress.advance_to,
                on_log=self._forward_log,
            )
            step_progress.finish()
        return result

    @typechecked
    def _run_local(
        self,
        data: list[AresSignal] | None,
        parameters: list[AresParameter] | None,
        progress_callback: Callable[[int], None],
    ) -> list[AresSignal]:
        """Executes one simulation run inside an already loaded worker process.

        Args:
            data (list[AresSignal] | None): Input signals or None.
            parameters (list[AresParameter] | None): Input parameters or None.
            progress_callback (Callable[[int], None]): Receives 10% boundary step indices.

        Returns:
            list[AresSignal]: Output signals for all time steps.
        """
        sim_result: dict[str, AresSignal] = {}
        if data:
            timestamps = np.array(data[0].timestamps, dtype=np.float32)
        else:
            timestamps = np.zeros((1,), dtype=np.float32)
        time_steps = len(timestamps)

        # mapping and casting of signal list
        data_dict = self._list_to_dict(data if data else [])
        mapped_data = self._map_sim_input_data(
            data_dict=data_dict,
            time_steps=time_steps,
            timestamps=timestamps,
        )
        mapped_data_dict = mapped_data.signals
        mapped_data_dict = self._input_typecast(
            sim_input=mapped_data_dict, dd_element_dict=self._dd.signals or {}
        )
        self._interface_consistency_check(
            interface_dict=mapped_data_dict, direction="Input"
        )
        # mapping and casting of parameter list
        parameter_dict = self._list_to_dict(parameters if parameters else [])
        mapped_parameter_dict = self._map_sim_input_parameters(
            parameter_dict=parameter_dict
        )
        mapped_parameter_dict = self._input_typecast(
            sim_input=mapped_parameter_dict, dd_element_dict=self._dd.parameters or {}
        )
        self._interface_consistency_check(
            interface_dict=mapped_parameter_dict, direction="Input"
        )

        if data:
            logger.info(
                f"The simulation starts at timestamps {min(timestamps):.3f} seconds "
                f"and ends at timestamps {max(timestamps):.3f} seconds - duration: "
                f"{max(timestamps) - min(timestamps):.3f} seconds",
            )
        else:
            logger.info(
                "No input data (time array) provided => executing single time step."
            )

        self._write_base_elements_to_dll(
            base_element_dict=mapped_parameter_dict, dd_scope=self._dd.parameters or {}
        )

        output_signals = [
            k for k, v in (self._dd.signals or {}).items() if v.type in ["out", "inout"]
        ]
        for signal in output_signals:
            size = self._dd.signals[signal].size
            np_dtype = self.DATATYPES[self._dd.signals[signal].datatype].np_dtype
            value = np.empty((time_steps, *size), dtype=np_dtype)
            sim_result[signal] = AresSignal(
                label=signal,
                timestamps=timestamps,
                value=value,
                description=self._dd.signals[signal].description,
                source=self.source_name,
                unit=self._dd.signals[signal].unit,
            )

        # running initialization function
        if self._sim_functions_init:
            logger.info("Running initialization functions...")
            for sim_function in self._sim_functions_init:
                sim_function()

        # running cyclical functions
        if self._sim_functions_cyclical:
            logger.info(f"Running cyclical functions for {time_steps} time steps...")
            step_progress = _ProgressNotifier(
                time_steps=time_steps,
                callback=progress_callback,
            )
            if self._sim_runner is not None:
                logger.info("Simulation variant c-runner is active.")
                self._run_c_runner(
                    sim_result=sim_result,
                    mapped_data_dict=mapped_data_dict,
                    output_signals=output_signals,
                    time_steps=time_steps,
                    progress=step_progress,
                    static_labels=mapped_data.static_labels,
                )
            else:
                logger.info("Simulation variant default python loop is active.")
                self._run_python_runner(
                    sim_result=sim_result,
                    mapped_data_dict=mapped_data_dict,
                    output_signals=output_signals,
                    time_steps=time_steps,
                    progress=step_progress,
                    static_labels=mapped_data.static_labels,
                )

        self._interface_consistency_check(interface_dict=sim_result, direction="Output")

        logger.info("ares simulation successfully finished.")
        return list(sim_result.values())

    @typechecked
    def _run_python_runner(
        self,
        sim_result: dict[str, AresSignal],
        mapped_data_dict: dict[str, AresSignal],
        output_signals: list[str],
        time_steps: int,
        progress: _StepProgress | _ProgressNotifier,
        static_labels: set[str],
    ):
        """Steps the simulation in Python, copying one time step at a time.

        Static inputs are written once before the loop;
        """
        dynamic_labels = set(mapped_data_dict) - static_labels
        if static_labels:
            self._write_base_elements_to_dll(
                base_element_dict=mapped_data_dict,
                dd_scope=self._dd.signals or {},
                time_step_idx=0,
                labels=static_labels,
            )
        for time_step_idx in range(time_steps):
            self._write_base_elements_to_dll(
                base_element_dict=mapped_data_dict,
                dd_scope=self._dd.signals or {},
                time_step_idx=time_step_idx,
                labels=dynamic_labels,
            )
            for sim_function in self._sim_functions_cyclical:
                sim_function()
            step_result = self._read_dll_interface()
            for signal in output_signals:
                sim_result[signal].value[time_step_idx] = step_result[signal]
            progress.advance()

    @typechecked
    def _run_c_runner(
        self,
        sim_result: dict[str, AresSignal],
        mapped_data_dict: dict[str, AresSignal],
        output_signals: list[str],
        time_steps: int,
        progress: _StepProgress | _ProgressNotifier,
        static_labels: set[str],
    ):
        """Steps the whole time series in one native call via the simulation runner.

        Static inputs are written once before the loop;
        """
        input_bindings: list[SignalBinding] = []
        for dd_element_name, dd_element_value in (self._dd.signals or {}).items():
            if dd_element_name not in mapped_data_dict:
                continue
            if not isinstance(dd_element_value, (InModel, InoutModel)):
                continue
            expected_dtype = np.dtype(
                self.DATATYPES[dd_element_value.datatype].np_dtype
            )
            value = np.ascontiguousarray(
                mapped_data_dict[dd_element_name].value, dtype=expected_dtype
            )
            input_bindings.append(
                self._build_binding(
                    dd_element_name=dd_element_name,
                    dd_element_value=dd_element_value,
                    value=value,
                    time_steps=time_steps,
                    write_once=dd_element_name in static_labels,
                )
            )

        output_bindings: list[SignalBinding] = []
        for signal in output_signals:
            output_bindings.append(
                self._build_binding(
                    dd_element_name=signal,
                    dd_element_value=self._dd.signals[signal],
                    value=sim_result[signal].value,
                    time_steps=time_steps,
                )
            )

        self._sim_runner.run(
            functions=self._sim_functions_cyclical,
            sim_steps=time_steps,
            inputs=input_bindings,
            outputs=output_bindings,
            progress_cb=progress.advance_to,
        )
        progress.finish()

    @error_msg(
        exception_msg="Failed to build simulation signal binding.",
        exception_map={
            ValueError: (
                "Signal buffer must have a leading time axis of length time_steps, "
                "trailing dimensions matching the data dictionary, and C-contiguous "
                "storage."
            ),
            TypeError: "Signal buffer dtype must match the data dictionary datatype.",
        },
        log=logger,
        include_args=[
            "dd_element_name",
            "dd_element_value",
            "time_steps",
            "write_once",
        ],
        instance_el=["file_path", "dd_path"],
    )
    @typechecked
    def _build_binding(
        self,
        dd_element_name: str,
        dd_element_value: SignalElement,
        value: np.ndarray,
        time_steps: int,
        write_once: bool = False,
    ) -> SignalBinding:
        """Validates one value buffer and binds it to its simulation global.

        Args:
            dd_element_name (str): Data Dictionary / shared-library variable name.
            dd_element_value (SignalElement): DD entry describing datatype and size.
            value (np.ndarray): Buffer whose first axis is the time dimension.
            time_steps (int): Expected length of the time axis.
            write_once (bool): Copy the buffer once before the loop. Only used
                for static ``in`` signals.

        Returns:
            SignalBinding: Validated binding ready for the C runner.
        """
        expected_shape = tuple(dd_element_value.size)
        if value.ndim < 1 or value.shape[0] != time_steps:
            raise ValueError()
        if tuple(value.shape[1:]) != expected_shape:
            raise ValueError()
        if not value.flags["C_CONTIGUOUS"]:
            raise ValueError()

        expected_dtype = np.dtype(self.DATATYPES[dd_element_value.datatype].np_dtype)
        if value.dtype != expected_dtype:
            raise TypeError()

        element_count = 1
        for dim in expected_shape:
            element_count *= dim
        return SignalBinding(
            buffer=value,
            target_global=ctypes.addressof(self._dll_interface[dd_element_name]),
            num_bytes=element_count * value.dtype.itemsize,
            write_once=write_once,
        )

    @staticmethod
    @typechecked
    def _list_to_dict(items: list[AresBaseType]) -> dict[str, AresBaseType]:
        """Converts a list of AresSignal or AresParameter objects to a dictionary keyed by label.

        Args:
            items (list[AresBaseType]): List of AresSignal or AresParameter objects.

        Returns:
            dict[str, AresBaseType]: Dictionary mapping item labels to the objects.
        """
        result_dict = {}
        for item in items:
            if item.label in result_dict:
                logger.warning(
                    f"Duplicate label '{item.label}' found - overwriting previous value."
                )
            result_dict[item.label] = item
        return result_dict

    @staticmethod
    def _resolve_mapping(
        dd_element_name: str,
        mapping_alternatives: list[Any],
        source_dict: Mapping[str, AresBaseType],
        element_kind: Literal["signal", "parameter"],
        source_kind: str,
    ) -> _MappingResolution | None:
        """Selects what a DD element is mapped to: a source element or a constant.

        The lookup order is the original name, then the 'mapping_alternatives' in the
        given order. A string alternative is an alias that is only used if it exists in
        the source; any other alternative is a constant and always matches.

        Args:
            dd_element_name (str): Name of the DD element to map.
            mapping_alternatives (list[Any]): Alternatives declared in the DD.
            source_dict (Mapping[str, AresBaseType]): Provided elements keyed by label.
            element_kind (Literal["signal", "parameter"]): Used for log messages.
            source_kind (str): Name of the source used for log messages.

        Returns:
            _MappingResolution | None: The selected source element or constant, or
                `None` if nothing matches.
        """
        if dd_element_name in source_dict:
            logger.debug(
                f"Data dictionary {element_kind} '{dd_element_name}' could be mapped to the original {element_kind} in {source_kind}.",
            )
            return _MappingResolution("source", source_dict[dd_element_name])

        for alternative_value in mapping_alternatives:
            if isinstance(alternative_value, str):
                if alternative_value in source_dict:
                    logger.info(
                        f"Data dictionary {element_kind} '{dd_element_name}' has been mapped to alternative '{alternative_value}' from {source_kind}.",
                    )
                    return _MappingResolution("source", source_dict[alternative_value])
            else:
                logger.info(
                    f"Data dictionary {element_kind} '{dd_element_name}' has been mapped to constant value {alternative_value}.",
                )
                return _MappingResolution("constant", alternative_value)
        return None

    @typechecked
    def _map_sim_input_data(
        self,
        data_dict: dict[str, AresSignal],
        time_steps: int,
        timestamps: np.ndarray,
    ) -> MappedSignals:
        """Maps the provided input data to the expected simulation variables from the DD.

        This method handles missing signals by checking for alternative names or, for
        pure ``in`` signals, assigning a default static value of 0. Unmapped ``inout``
        signals are left untouched, so the simulation unit keeps ownership of their
        value instead of receiving a synthesized input every step. Labels whose value
        is a constant alternative or the default are reported in ``static_labels``
        (pure ``in`` signals only), so the runners can copy them once instead of every
        step.

        Args:
            data_dict (dict[str, AresSignal]): Dictionary of input signals keyed by signal label.
            time_steps (int): The total number of simulation steps.
            timestamps (np.ndarray): Timestamps vector

        Returns:
            MappedSignals: Mapped AresSignal objects plus the labels of static inputs.
        """

        mapped_data_dict: dict[str, AresSignal] = {}
        static_labels: set[str] = set()

        for dd_element_name, dd_element_value in (self._dd.signals or {}).items():
            try:
                if not isinstance(dd_element_value, (InModel, InoutModel)):
                    continue

                resolution = self._resolve_mapping(
                    dd_element_name=dd_element_name,
                    mapping_alternatives=dd_element_value.mapping_alternatives,
                    source_dict=data_dict,
                    element_kind="signal",
                    source_kind="data source",
                )

                if resolution is not None and resolution.kind == "source":
                    mapped_data_dict[dd_element_name] = resolution.value
                    continue

                if resolution is None and isinstance(dd_element_value, InoutModel):
                    logger.debug(
                        f"Data dictionary inout signal '{dd_element_name}' has no "
                        "input mapping; leaving its value to the simulation unit.",
                    )
                    continue

                # constants and defaults are identical for every time step
                if resolution is None:
                    constant_value = 0
                    description = f"Default value: {constant_value}"
                    logger.warning(
                        f"Data dictionary signal '{dd_element_name}' could not be mapped. Default constant value 0 has been assigned.",
                    )
                else:
                    constant_value = resolution.value
                    description = f"Static value as alternative: {constant_value}"

                np_dtype = self.DATATYPES[dd_element_value.datatype].np_dtype
                mapped_data_dict[dd_element_name] = AresSignal(
                    label=dd_element_name,
                    value=np.full(
                        (time_steps, *dd_element_value.size),
                        constant_value,
                        dtype=np_dtype,
                    ),
                    timestamps=timestamps,
                    description=description,
                )
                if isinstance(dd_element_value, InModel):
                    static_labels.add(dd_element_name)

            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(
                    f"Mapping simulation signal '{dd_element_name}' failed: {e}"
                ) from e

        logger.debug(
            "Mapping dynamic simulation input to data source has been successfully finished."
        )
        return MappedSignals(signals=mapped_data_dict, static_labels=static_labels)

    @typechecked
    def _map_sim_input_parameters(
        self, parameter_dict: dict[str, AresParameter]
    ) -> dict[str, AresParameter]:
        """Maps the provided parameters to the expected simulation variables from the DD.

        Handles missing parameters by checking mapping_alternatives. Parameters that
        cannot be mapped at all are left out, so the simulation unit keeps its own
        initial value. Unlike signal mapping, parameters have no time dimension.

        Args:
            parameter_dict (dict[str, AresParameter]): Dictionary of input parameters
                keyed by label.

        Returns:
            dict[str, AresParameter]: A dictionary of all DD parameters that could be
                mapped to either a provided or an alternative value.
        """
        mapped_parameter_dict: dict[str, AresParameter] = {}

        for dd_element_name, dd_element_value in (self._dd.parameters or {}).items():
            try:
                resolution = self._resolve_mapping(
                    dd_element_name=dd_element_name,
                    mapping_alternatives=dd_element_value.mapping_alternatives,
                    source_dict=parameter_dict,
                    element_kind="parameter",
                    source_kind="parameter source",
                )

                if resolution is None:
                    logger.warning(
                        f"Data dictionary parameter '{dd_element_name}' could not be mapped. "
                        "No value is written, the simulation unit keeps its initial value.",
                    )
                elif resolution.kind == "source":
                    mapped_parameter_dict[dd_element_name] = resolution.value
                else:
                    np_dtype = self.DATATYPES[dd_element_value.datatype].np_dtype
                    mapped_parameter_dict[dd_element_name] = AresParameter(
                        label=dd_element_name,
                        value=np.full(
                            dd_element_value.size, resolution.value, dtype=np_dtype
                        ),
                        description=f"Static value: {resolution.value}",
                    )

            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(
                    f"Mapping simulation parameter '{dd_element_name}' failed: {e}"
                ) from e

        logger.debug("Mapping parameter input has been successfully finished.")
        return mapped_parameter_dict

    @typechecked
    def _write_value_to_dll(
        self,
        dd_element_name: str,
        input_value: np.ndarray | np.generic,
        size: list[int],
    ):
        """Core method to write a single value to the DLL interface.

        Handles scalars and arrays with any number of dimensions by writing the
        appropriate data structure to the ctypes interface.

        Args:
            dd_element_name (str): Name of the variable in the DLL interface.
            input_value (np.ndarray | np.generic): The value to write (numpy array or numpy scalar).
            size (list[int]): Array shape from the Data Dictionary; an empty list denotes a scalar.
        """
        if len(size) == 0:
            self._dll_interface[dd_element_name].value = input_value.item()
        else:
            np.ctypeslib.as_array(self._dll_interface[dd_element_name])[:] = input_value

    @typechecked
    def _write_base_elements_to_dll(
        self,
        base_element_dict: Mapping[str, AresSignal | AresParameter],
        dd_scope: Mapping[str, SignalElement | ParameterModel],
        time_step_idx: int | None = None,
        labels: set[str] | None = None,
    ):
        """Writes base elements (parameters or signals) to the DLL interface.

        This method handles both parameters (no time dimension) and signals (with time
        dimension). For signals, provide ``time_step_idx`` to index into the value array.

        Args:
            base_element_dict (Mapping[str, AresSignal | AresParameter]): Mapping of
                AresSignal or AresParameter objects keyed by label.
            dd_scope (Mapping[str, SignalElement | ParameterModel]): The corresponding
                section from the Data Dictionary (signals or parameters).
            time_step_idx (int | None): Time step index for signal values. Use ``None``
                for parameters which have no time dimension.
            labels (set[str] | None): When given, only write elements whose labels are
                in this set. ``None`` writes every element in ``dd_scope``.
        """
        for dd_element_name, dd_element_value in dd_scope.items():
            if labels is not None and dd_element_name not in labels:
                continue
            try:
                if isinstance(dd_element_value, OutModel):
                    continue

                if dd_element_name in base_element_dict:
                    raw_value = base_element_dict[dd_element_name].value
                    input_value = (
                        raw_value[time_step_idx]
                        if time_step_idx is not None
                        else raw_value
                    )
                    size = dd_element_value.size
                    self._write_value_to_dll(
                        dd_element_name=dd_element_name,
                        input_value=input_value,
                        size=size,
                    )
                else:
                    logger.warning(
                        f"Element '{dd_element_name}' defined in data dictionary but not provided in input.",
                    )

            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(
                    f"Writing element '{dd_element_name}' to '{self.file_path}' failed: {e}"
                ) from e

    @typechecked
    def _input_typecast(
        self,
        sim_input: dict[str, AresBaseType],
        dd_element_dict: Mapping[str, SignalElement | ParameterModel],
    ) -> dict[str, AresBaseType]:
        """Cast all values in the input dictionary to the numpy dtypes defined in the Data Dictionary.

        Ensures all AresSignal and AresParameter values are in the correct numeric format
        before being written to the simulation interface. Every matching entry is cast on
        a shallow copy, so the provided objects keep their dtype and several DD elements
        can share one source while each gets its own dtype.

        Args:
            sim_input (dict[str, AresBaseType]): Dictionary of AresSignal or AresParameter
                objects keyed by label.
            dd_element_dict (Mapping[str, SignalElement | ParameterModel]): Data Dictionary
                section (signals or parameters) providing the expected dtypes.

        Returns:
            dict[str, AresBaseType]: A new dictionary where each matching entry is a copy
                cast to its DD dtype. The input dictionary is not modified.
        """
        sim_input_typed = dict(sim_input)
        for dd_element_name, dd_element_value in dd_element_dict.items():
            try:
                if dd_element_name not in sim_input:
                    continue
                typed_element = copy.copy(sim_input[dd_element_name])
                typed_element.dtype_cast(
                    self.DATATYPES[dd_element_value.datatype].np_dtype
                )
                sim_input_typed[dd_element_name] = typed_element
            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(
                    f"Typecast of DD element '{dd_element_name}' to '{dd_element_value.datatype}' failed: {e}"
                ) from e
        return sim_input_typed

    @typechecked
    def _read_dll_interface(self) -> dict[str, Any]:
        """Reads the current values of the global C variables from the shared library.

        It only reads from variables marked as `'out'` or `'inout'` in the Data Dictionary.

        Returns:
            dict[str, Any]: A dictionary where keys are the variable names and values are their current
                values read from the C library for the current time step.
        """
        step_result: dict[str, Any] = {}
        for dd_element_name, dd_element_value in (self._dd.signals or {}).items():
            try:
                if not isinstance(dd_element_value, (OutModel, InoutModel)):
                    continue

                sim_var = self._dll_interface[dd_element_name]
                size = dd_element_value.size
                np_dtype = self.DATATYPES[dd_element_value.datatype].np_dtype

                if not size:
                    step_result[dd_element_name] = np.array(
                        sim_var.value, dtype=np_dtype
                    )
                else:
                    step_result[dd_element_name] = np.ctypeslib.as_array(sim_var)

            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(
                    f"Reading output value '{dd_element_name}' from '{self.file_path}' failed: {e}"
                ) from e

        return step_result

    @typechecked
    def input_keys(
        self, dd_element_type: Literal["signals", "parameters"]
    ) -> list[str]:
        """Returns a list of unique keys defined in the Data Dictionary for the given element type.

        For ``"signals"``, only entries with type ``"in"`` or ``"inout"`` are included.
        For ``"parameters"``, all entries are included regardless of direction.

        In both cases, string entries from ``mapping_alternatives`` are appended as
        additional lookup keys.

        Args:
            dd_element_type (Literal["signals", "parameters"]): The DD section to read.
                Must be either ``"signals"`` or ``"parameters"``.

        Returns:
            list[str]: Ordered list of unique DD keys and their string alternatives.
        """
        dd_element_keys = []

        dd_scope = (
            self._dd.signals if dd_element_type == "signals" else self._dd.parameters
        )
        for dd_element_name, dd_element_value in (dd_scope or {}).items():
            if isinstance(dd_element_value, OutModel):
                continue
            if dd_element_name not in dd_element_keys:
                dd_element_keys.append(dd_element_name)
            for alternative in dd_element_value.mapping_alternatives:
                if isinstance(alternative, str) and alternative not in dd_element_keys:
                    dd_element_keys.append(alternative)

        return dd_element_keys

    @typechecked
    def _interface_consistency_check(
        self,
        interface_dict: Mapping[str, AresSignal | AresParameter],
        direction: Literal["Input", "Output"],
    ):
        """Checks all values in the interface dictionary for NaN or Inf and logs warnings.

        Iterates over each entry in the interface dictionary. For floating-point
        dtypes, checks whether any element contains NaN or Inf. Integer and boolean
        dtypes are skipped as they cannot represent these special values.

        Args:
            interface_dict (Mapping[str, AresSignal | AresParameter]): Mapping of
                AresSignal or AresParameter objects to validate.
            direction (Literal["Input", "Output"]): Direction context used in warning
                messages to indicate whether the affected variable is an input or output.
        """
        for label, element in interface_dict.items():
            try:
                value = element.value
                if not np.issubdtype(value.dtype, np.floating):
                    continue
                if np.any(np.isnan(value)):
                    logger.warning(
                        f"There might be a problem regarding data consistency. {direction} variable '{label}' contains NaN values."
                    )
                if np.any(np.isinf(value)):
                    logger.warning(
                        f"There might be a problem regarding data consistency. {direction} variable '{label}' contains Inf values."
                    )
            except (AttributeError, TypeError, ValueError) as e:
                raise ValueError(
                    f"Could not check {direction} variable '{label}' for NaN/Inf: {e}"
                ) from e


def ares_plugin(plugin_input: SimUnitElement):
    """ARES plugin entrypoint for sim_unit elements.

    Instantiates a :class:`SimUnit`, resolves input data and parameters from the
    workflow caches, runs the simulation for every data/parameter combination, and
    stores the results back into the :class:`AresDataInterface` cache.

    Args:
        plugin_input (SimUnitElement): Pydantic model containing all plugin configuration
            and data, including ``file_path``, ``data_dictionary``, ``parameter_obj``,
            ``data_obj``, and related workflow fields.
    """

    parameter_lists: list[list[AresParamInterface]] = plugin_input.parameter_obj
    data_lists: list[list[AresDataInterface]] = plugin_input.data_obj

    if not parameter_lists:
        parameter_lists = [[AresParamInterface.create()]]
    if not data_lists:
        data_lists = [[AresDataInterface.create()]]

    sim_unit = SimUnit(
        file_path=plugin_input.file_path,
        dd_path=plugin_input.data_dictionary,
        source_name=plugin_input.name,
    )

    label_filter_signal = sim_unit.input_keys("signals")
    label_filter_parameter = sim_unit.input_keys("parameters")

    total_variants = sum(
        len(parameter_list) for parameter_list in parameter_lists
    ) * sum(len(data_list) for data_list in data_lists)

    parameter_inputs: list[tuple[AresParamInterface, list[AresParameter]]] = []
    for parameter_list in parameter_lists:
        for parameter_obj in parameter_list:
            parameter_inputs.append(
                (
                    parameter_obj,
                    parameter_obj.get(
                        label_filter=label_filter_parameter,
                        transpose=plugin_input.transpose_parameter,
                    ),
                )
            )

    with AresProgress("Simulation Variants", total=total_variants) as progress:
        for data_list in data_lists:
            for data_obj in data_list:
                sim_data = data_obj.get(
                    stepsize=plugin_input.stepsize,
                    label_filter=label_filter_signal,
                    vstack_pattern=plugin_input.vstack_pattern,
                    resample_method=plugin_input.resample_method,
                    resample_tolerance=plugin_input.resample_tolerance,
                    source_priority=plugin_input.source_priority,
                )

                for parameter_obj, sim_parameters in parameter_inputs:
                    dependencies = [parameter_obj.hash, data_obj.hash]

                    sim_result = sim_unit.run(
                        data=sim_data,
                        parameters=sim_parameters,
                    )

                    if sim_result is not None:
                        AresDataInterface.create(
                            data=sim_result,
                            dependencies=dependencies,
                        )
                    else:
                        logger.warning(
                            f"Simulation returned no result for parameter hash '{parameter_obj.hash}' "
                            f"and data hash '{data_obj.hash}'."
                        )
                    progress.advance()
