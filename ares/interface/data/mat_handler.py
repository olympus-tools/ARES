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

from collections import Counter
from pathlib import Path
from typing import override

from mati.mati import MatInterface, MatSignal

from ares.interface.data.ares_data_interface import AresDataInterface
from ares.interface.data.ares_signal import AresSignal
from ares.pydantic_models.workflow_model import VStackPatternElement
from ares.utils.decorators import error_msg, safely_run
from ares.utils.logger import create_logger
from ares.utils.resolve_label_filter import resolve_label_filter
from ares.utils.typechecked_dev import typechecked_dev as typechecked

logger = create_logger(name=__name__)


class MATHandler(AresDataInterface):
    """A class to allow ARES to interact with *.mat files via MATI.

    Mat-files can come in two major versions:
    - Version 7.3 = HDF5 based with a MATLAB-specific header.
    - Version 7/6/4 = legacy MATLAB format.

    MATI uses h5py for version 7.3 and scipy for the legacy versions. By
    default, data is written in MAT version 7.3 using the MATI timeseries
    struct layout ('Time' and 'Data' members with metadata for MATLAB).
    Reading supports all MATI-supported versions and layouts.

    See the MATI documentation for supported layouts and limitations.
    """

    @typechecked
    def __init__(
        self,
        file_path: Path | None = None,
        data: list[AresSignal] | None = None,
        vstack_pattern: list[VStackPatternElement] | None = None,
        stepsize: int | None = None,
        label_filter: list[str] | None = None,
        resample_method: str | None = None,
        resample_tolerance: int | None = None,
        **kwargs,
    ):
        """Initialize MATHandler and prepare available signals.

        In read mode, the MAT file is read as a whole during initialization
        because MATI has no metadata-only API to enumerate signals without
        decoding them. In write mode, signals are collected in memory and can
        be saved with `_save()`.

        Args:
            file_path (Path | None): Path to the mat file to load or write.
            data (list[AresSignal] | None): Optional list of AresSignal objects to initialize with.
            vstack_pattern (list[VStackPatternElement] | None): Pattern (regex) used to stack AresSignal's.
            stepsize (int | None): Accepted for compatibility; pass to ``get()`` to
                resample signals.
            label_filter (list[str] | None): Optional list of signal names or patterns to filter.
            resample_method (str | None): Accepted for compatibility; pass to ``get()``
                to select the resampling method.
            resample_tolerance (int | None): Accepted for compatibility; pass to
                ``get()`` to set the resampling tolerance.
            **kwargs (Any): Additional arguments, e.g. dependencies or
                `struct_list` passed to MatInterface.get().
        """
        AresDataInterface.__init__(
            self,
            file_path=file_path,
            dependencies=kwargs.pop("dependencies", None),
            vstack_pattern=vstack_pattern,
            label_filter=label_filter,
        )
        self.file_path: str | None = str(file_path) if file_path is not None else None

        if (
            hasattr(self, "data") and hasattr(self, "hash")
        ):  # flyweight-pattern: mat-file already loaded, "__new__" returned cached instance
            return

        # flyweight-pattern: initialize once; the temporary instance created by
        # "__new__" has no "hash" attribute and must not read the file.
        self.data: list[AresSignal] = []
        self._available_signals: set[str] = set()

        if self.file_path is None:
            if data:
                self.add(data=data, **kwargs)
        elif hasattr(self, "hash"):
            self._load_signals(**kwargs)

    @override
    @safely_run(
        default_return=None,
        exception_msg="For some reason the .mat file could not be saved.",
        log=logger,
        include_args=["output_path"],
    )
    @typechecked
    def _save(self, output_path: Path, **kwargs):
        """Save mat file. Default from MatInterface is version 7.3.

        Args:
            output_path (Path): Absolute path where the mat file should be written.
            **kwargs (Any): Additional arguments passed to MatInterface.write().
        """
        label_counts = Counter(signal.label for signal in self.data)
        duplicate_labels = sorted(
            label for label, count in label_counts.items() if count > 1
        )
        if duplicate_labels:
            error_text = (
                "MAT files do not support duplicate signal labels: "
                f"{duplicate_labels}. Resolve duplicates before saving."
            )
            logger.error(error_text)
            raise ValueError(error_text)

        signals: list[MatSignal] = [
            {
                "label": signal.label,
                "timestamps": signal.timestamps,
                "value": signal.value,
            }
            for signal in self.data
        ]

        MatInterface.write(output_path, signals, **kwargs)
        logger.info(f"Successfully saved mat data file: {output_path.resolve()}.")

    @override
    @error_msg(
        exception_msg="Error in mat-handler get function.",
        log=logger,
    )
    @typechecked
    def get(
        self,
        label_filter: list[str] | None = None,
        stepsize: int | None = None,
        resample_tolerance: int | None = None,
        resample_method: str | None = None,
        vstack_pattern: list[VStackPatternElement] | None = None,
        source_priority: list[str] | None = None,
        **kwargs,
    ) -> list[AresSignal] | None:
        """Get signals from mat file with optional resampling.

        Args:
            label_filter (list[str] | None): List of signal names or pattern to read from mat file.
                If None, all available signals are read. Defaults to None.
            stepsize (int | None): Step size for resampling signals in milliseconds.
                If None, no resampling is performed. Defaults to None.
            resample_tolerance (int | None): Maximum allowed absolute deviation in number
                of timesteps between the current signal time vector (within common overlap)
                and the generated resample time vector. If all signals are within tolerance,
                resampling is skipped. Defaults to None.
            resample_method (str | None): Resampling method forwarded to AresSignal.resample().
                Supported values depend on AresSignal, e.g. "linear", "cubic", "windowedsinc".
                Defaults to None (treated as "linear").
            vstack_pattern (list[VStackPatternElement] | None): Pattern (regex) used to stack AresSignal's.
            source_priority (list[str] | None): Ignored because MATI does not persist source metadata.
            **kwargs (Any): Additional arguments accepted for interface compatibility.

        Returns:
            list[AresSignal] | None: List of AresSignal objects, optionally resampled to common time vector.
                Returns None if no signals were found.
        """
        vstack_pattern = (
            self._vstack_pattern
            if vstack_pattern is None
            else (self._vstack_pattern or []) + vstack_pattern
        )

        label_filter = self._label_filter if label_filter is None else label_filter

        tmp_data = (
            self._get_signals(label_filter=list(self._available_signals))
            if label_filter is None
            else self._get_signals(
                label_filter=resolve_label_filter(
                    label_filter=label_filter,
                    available_elements=sorted(self._available_signals),
                )
            )
        )

        if not tmp_data:
            return None

        if vstack_pattern:
            logger.debug(
                f"Vertical stacking will be applied considering regex: {vstack_pattern}."
            )
            tmp_data = self._vstack(data=tmp_data, vstack_pattern=vstack_pattern)

        if stepsize:
            logger.debug(f"Resampling all signals to: {stepsize} ms.")
            return self._resample(
                data=tmp_data,
                stepsize=stepsize,
                resample_method=resample_method,
                resample_tolerance=resample_tolerance,
            )
        else:
            return tmp_data

    @typechecked
    def _load_signals(self, **kwargs):
        """Load all signals from the mat file into memory.

        MATI has no metadata-only API to enumerate signals without decoding
        them, so the whole file is read during initialization.

        Args:
            **kwargs (Any): Additional arguments passed to MatInterface.get(),
                e.g. 'struct_list' (list[str]) to read from specific structs.
        """
        if self.file_path is None:
            return

        new_signals = MatInterface.get(
            file_path=Path(self.file_path),
            label_filter=None,
            **kwargs,
        )

        for signal in new_signals:
            label = signal["label"]
            timestamps = signal.get("timestamps")
            value = signal.get("value")

            if timestamps is None or value is None:
                logger.warning(
                    f"Signal '{label}' has no timestamps or values and is skipped."
                )
                continue

            self.data.append(
                AresSignal(label=label, timestamps=timestamps, value=value)
            )
            self._available_signals.add(label)

    @typechecked
    def _get_signals(
        self,
        label_filter: list[str],
    ) -> list[AresSignal]:
        """Return cached AresSignal objects matching the given labels.

        Args:
            label_filter (list[str]): List of signal names to retrieve.

        Returns:
            list[AresSignal]: List of AresSignal objects extracted from the mat file.
                Contains every occurrence of each signal that was found.
        """
        selected_labels = set(label_filter)
        return [signal for signal in self.data if signal.label in selected_labels]

    @override
    @error_msg(
        exception_msg="Error in mat-handler add function.",
        log=logger,
    )
    @typechecked
    def add(self, data: list[AresSignal], **kwargs):
        """Add AresSignal objects to mat file.

        Signals sharing a label are all kept (e.g. the same signal from
        different sources). Resolving duplicate labels is the responsibility of
        the caller, because MAT files store each signal under a unique
        top-level group name.

        Args:
            data (list[AresSignal]): List of AresSignal objects to append to mat file.
            **kwargs (Any): Not used, accepted for interface compatibility.
        """
        for signal in data:
            if signal.ndim < 1:
                logger.warning(
                    f"Unsupported signal dimension of signal '{signal.label}': {signal.ndim}."
                )
                continue
            self.data.append(signal)
            self._available_signals.add(signal.label)
