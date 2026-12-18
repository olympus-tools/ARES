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

Copyright 2025 olympus-tools contributors. Dependencies and licenses
are listed in the NOTICE file:

    https://github.com/olympus-tools/ARES/blob/master/NOTICE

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

import ctypes
import hashlib
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy.typing as npt

from ares.utils.decorators import safely_run
from ares.utils.hash import bin_based_hash
from ares.utils.logger import create_logger

logger = create_logger(name=__name__)

# environment variables to adapt behavior
OVERRIDE_ENV = "ARES_SIM_RUNNER"
CACHE_ENV = "ARES_SIM_RUNNER_CACHE"
COMPILER_ENV = "ARES_CC"
COMPILER_CANDIDATES = ("cc", "gcc", "clang")

# ctypes prototypes mirroring the C types declared in `sim_interface.h`.
GFUNCTYPE = ctypes.CFUNCTYPE(None)  # GlobalSimFunc
PROGRESS_CB = ctypes.CFUNCTYPE(None, ctypes.c_int)  # ProgressCb(int step_idx)


class CSignalMapping(ctypes.Structure):
    """Struct connecting ARES data memory and a simulation unit global.

    Used for both inputs and outputs: fields and layout must match
    `struct SignalMapping` in `sim_interface.h`.
    """

    _fields_ = [
        ("data_buffer", ctypes.c_void_p),
        ("target_global", ctypes.c_void_p),
        ("num_bytes", ctypes.c_size_t),
        ("write_once", ctypes.c_bool),
    ]


class CSignalList(ctypes.Structure):
    """Ordered list of signal mappings datatype.

    Field names and layout must match ``struct SignalList`` in
    ``sim_interface.h``.
    """

    _fields_ = [
        ("signals", ctypes.POINTER(CSignalMapping)),
        ("num_signals", ctypes.c_int),
    ]


@dataclass(frozen=True)
class SignalBinding:
    """One ARES buffer bound to a simulation-unit global.
    Python-side implementation of 'CSignalMapping'.

    The 'buffer' reference is the ownership anchor: it keeps the NumPy
    memory that the C side accesses alive for as long as this binding (and any
    :class:`SignalListBuffer` holding it) exists.

    Args:
        buffer: C-contiguous array whose first axis is the time dimension.
            Row source for inputs, row sink for outputs.
        target_global: Address (int) of the simulation unit's global variable.
        num_bytes: Bytes transferred per time step (= dtype itemsize * number of
            elements per row, i.e. the product of the data-dictionary size).
        write_once: When True the copy happens once before the loop. Only
            honoured for inputs; only the first row (index 0) of 'buffer' is
            copied and later rows are ignored.
    """

    buffer: npt.NDArray
    target_global: int
    num_bytes: int
    write_once: bool = False


class SignalListBuffer:
    """Owns a :class:`CSignalList` and every memory region it points to.

    A ``CSignalList`` only stores raw pointers. This container keeps both the
    ``SignalBinding`` objects (and therefore their NumPy buffers) and the
    backing ``CSignalMapping`` array alive, so the pointers stay valid for the
    duration of the C call.

    Args:
        bindings (list[SignalBinding]): Python-side signal mappings to pack.
    """

    def __init__(self, bindings: list[SignalBinding]) -> None:
        self._bindings = bindings
        self._mappings = (CSignalMapping * len(bindings))()
        for slot, binding in zip(self._mappings, bindings):
            slot.data_buffer = binding.buffer.ctypes.data
            slot.target_global = binding.target_global
            slot.num_bytes = binding.num_bytes
            slot.write_once = binding.write_once
        self.signal_list = CSignalList(
            ctypes.cast(self._mappings, ctypes.POINTER(CSignalMapping)),
            len(bindings),
        )


class SimulationRunner:
    """Builds and loads the generic C simulation runner.

    The runner is a tiny shared library compiled from 'sim_interface.c'.
    It is built once, cached in the user cache directory, and reused.
    """

    def __init__(self, library: ctypes.CDLL):
        """Wraps a loaded runner library (sim_interface.c) and
           binds its native entry point.

        Args:
            library (ctypes.CDLL): Loaded 'sim_interface' shared library.
        """
        self._library = library
        # INFO: hard coded mapping from 'sim_interface.c'
        self._run_global_simulation = library.run_global_simulation
        self._run_global_simulation.argtypes = [
            ctypes.POINTER(GFUNCTYPE),
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(CSignalList),
            ctypes.POINTER(CSignalList),
            PROGRESS_CB,
        ]
        self._run_global_simulation.restype = ctypes.c_int

    @staticmethod
    def _source_path() -> Path:
        return Path(__file__).with_name("sim_interface.c")

    @staticmethod
    def _header_path() -> Path:
        return Path(__file__).with_name("sim_interface.h")

    @classmethod
    def _cached_library_path(cls) -> Path:
        digest = hashlib.sha256()
        for path in (cls._source_path(), cls._header_path()):
            digest.update(bin_based_hash(path).encode("ascii"))
        digest_hex = digest.hexdigest()[
            :16
        ]  # magic numer: 16 to keep filename somewhat short
        return cls._cache_dir() / f"sim_interface-{digest_hex}{cls._library_suffix()}"

    @staticmethod
    @safely_run(
        default_return=None,
        exception_msg="Loading sim_interface.c library failed.",
        log=logger,
    )
    def _load(path: Path) -> ctypes.CDLL | None:
        return ctypes.CDLL(str(path))

    @classmethod
    def _compile(cls, out_path: Path) -> bool:
        """Compiles 'sim_interface.c' into 'out_path'.

        Args:
            out_path (Path): Destination path for the compiled shared library.

        Returns:
            bool: 'True' when compilation succeeded, 'False' otherwise.
        """
        compiler = cls._get_compiler()
        if compiler is None:
            logger.debug(
                "No C compiler found to build the simulation runner (tried %s).",
                ", ".join(
                    [os.environ.get(COMPILER_ENV)] + list(COMPILER_CANDIDATES)
                    if os.environ.get(COMPILER_ENV)
                    else COMPILER_CANDIDATES
                ),
            )
            return False

        if os.name == "nt":  # windows
            flags = ["-shared", "-O2"]
        else:  # linux
            flags = ["-shared", "-fPIC", "-O2"]

        tmp_path = out_path.with_name(f"{out_path.name}.tmp{os.getpid()}")
        command = [compiler, *flags, "-o", str(tmp_path), str(cls._source_path())]
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            tmp_path.replace(out_path)
        except (subprocess.SubprocessError, OSError) as e:
            details = ""
            if isinstance(e, subprocess.CalledProcessError) and e.stderr:
                details = f" Compiler output: {e.stderr.strip()}"
            logger.warning("Compiling the simulation runner failed: %s%s", e, details)
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError as cleanup_error:
                logger.debug(
                    "Cleaning up temporary runner file '%s' failed: %s",
                    tmp_path,
                    cleanup_error,
                )
            return False
        return True

    @classmethod
    def load(cls) -> "SimulationRunner | None":
        """Build, load the 'SimulationRunner' library (sim_interface.c compiled).

        The behaviour can be adapted via the environment variable 'ARES_SIM_RUNNER':
            - 'python': the Python per-step loop is used (no compiler necessary)
            - 'crunner': the C simulation runner is required; failure is an error
            - 'auto': try the C runner, fall back to Python

        Raises:
            ValueError: If 'ARES_SIM_RUNNER' holds an unknown value.
            RuntimeError: If 'crunner' was forced but the runner is unavailable.

        Returns:
            A ready-to-use :class:`SimulationRunner`, or ``None`` when the
            Python stepping loop should be used instead.
        """
        override = os.environ.get(OVERRIDE_ENV, "").strip().lower()
        if override not in ("", "python", "crunner", "auto"):
            raise ValueError(
                f"{OVERRIDE_ENV}={override!r} is invalid; expected 'python', "
                "'crunner', 'auto'."
            )
        force_python = override == "python"
        force_crunner = override == "crunner"

        if force_python:
            logger.debug("ARES_SIM_RUNNER=python: using the Python loop.")
            return None

        missing_paths = [
            path
            for path in (cls._source_path(), cls._header_path())
            if not path.exists()
        ]
        if missing_paths:
            missing = ", ".join(f"'{path}'" for path in missing_paths)
            if force_crunner:
                raise RuntimeError(
                    f"ARES_SIM_RUNNER={override} requires the C simulation runner, "
                    f"but {missing} is missing."
                )
            logger.debug(
                "sim_interface source files not found (%s): using the Python loop.",
                missing,
            )
            return None

        cached: Path | None = None
        runner: SimulationRunner | None = None
        error: Exception | None = None
        try:
            cached = cls._cached_library_path()
            library = cls._load(cached)
            if library is None and cls._compile(cached):
                library = cls._load(cached)
            if library is not None:
                runner = cls(library)
        except (OSError, subprocess.SubprocessError, AttributeError) as e:
            error = e

        if runner is None:
            if force_crunner:
                raise RuntimeError(
                    f"ARES_SIM_RUNNER={override} requires the C simulation runner, "
                    f"but it could not be built from '{cls._source_path()}'."
                ) from error
            if error is not None:
                logger.warning(
                    "C simulation runner unavailable (%s); falling back to the Python loop.",
                    error,
                )
            else:
                logger.warning(
                    "C simulation runner unavailable; falling back to the Python loop."
                )
            return None

        logger.info("C simulation runner loaded from '%s'.", cached)
        return runner

    def run(
        self,
        functions: ctypes.Array,
        num_functions: int,
        sim_steps: int,
        inputs: SignalListBuffer | None,
        outputs: SignalListBuffer | None,
        progress_cb: PROGRESS_CB | None = None,
    ) -> int:
        """Execute the simulation in C.

        Args:
            functions: ctypes array of 'GlobalSimFunc' entries (the cyclical
                simulation functions) which must outlive this call.
            num_functions: Number of entries in 'functions'.
            sim_steps: Number of time steps to simulate.
            inputs: Owned input signal mappings (pass an empty 'SignalListBuffer'
                for no inputs; the C runner rejects a NULL list).
            outputs: Owned output signal mappings (pass an empty
                'SignalListBuffer' for no outputs).
            progress_cb: Optional callback fired at the 10% boundaries of the
                step range.

        Returns:
            The runner's return code (0 :success, 1: fail).
        """
        return self._run_global_simulation(
            functions,
            num_functions,
            sim_steps,
            ctypes.byref(inputs.signal_list) if inputs is not None else None,
            ctypes.byref(outputs.signal_list) if outputs is not None else None,
            progress_cb if progress_cb is not None else PROGRESS_CB(),
        )

    @staticmethod
    def _library_suffix() -> str:
        if os.name == "nt":
            return ".dll"
        return ".so"

    @staticmethod
    def _cache_dir() -> Path:
        override = os.environ.get(CACHE_ENV)
        if override:
            return Path(override).expanduser()
        if os.name == "nt":
            base = Path(
                os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
            )
        else:
            base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        return base / "ares"

    @staticmethod
    def _get_compiler() -> str | None:
        """Finds available C compiler on system.
           Available compilers are defined/can be changed
           through environment variable 'COMPILER_CANDIDATES'.

        Returns:
            str | None: Resolved compiler path, or 'None' if none was found.
        """
        candidates = []
        configured = os.environ.get(COMPILER_ENV)
        if configured:
            candidates.append(configured)
        candidates.extend(COMPILER_CANDIDATES)
        for candidate in candidates:
            compiler_path = shutil.which(candidate)
            if compiler_path:
                return compiler_path
        return None
