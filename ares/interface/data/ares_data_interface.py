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

import logging
import re
from abc import ABC, abstractmethod
from collections import defaultdict
from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar

import numpy as np

from ares.interface.data.ares_signal import AresSignal
from ares.pydantic_models.workflow_model import DataElement, VStackPatternElement
from ares.utils.decorators import error_msg
from ares.utils.eval_output_path import eval_output_path
from ares.utils.hash import calculate_hash
from ares.utils.logger import create_logger
from ares.utils.progress import AresProgress
from ares.utils.typechecked_dev import typechecked_dev as typechecked

logger = create_logger(name=__name__)


class AresDataInterface(ABC):
    """Abstract base class for data interfaces in ARES.

    This interface defines the contract for all data handlers in ARES.
    Implements flyweight pattern based on content hash (sha256) to ensure
    that identical data objects share the same instance.

    The flyweight pattern is implemented via __new__ - identical file contents
    will automatically return the same cached instance.
    """

    cache: ClassVar[dict[str, "AresDataInterface"]] = {}
    tmp_hash_lists: ClassVar[list[str]] = []
    _handlers: ClassVar[dict[str, type["AresDataInterface"]]] = {}

    @typechecked
    def __new__(
        cls,
        file_path: Path | None = None,
        data: list[AresSignal] | None = None,
        **kwargs,
    ):
        """Implement flyweight pattern based on content hash.

        Creates a new instance only if the content hash doesn't exist yet.
        Otherwise returns the existing cached instance.

        Args:
            file_path (Path | None): Path to the data file to load
            data (list[AresSignal] | None): Optional list of AresSignal objects for initialization
            **kwargs (Any): Additional arguments for subclass initialization

        Returns:
            AresDataInterface: New or cached instance based on content hash
        """
        # neither file_path nor signals provided - create uncached instance
        if file_path is None and data is None:
            cls.cache.pop("empty_instance_no_hash", None)
            empty_instance = super().__new__(cls)
            object.__setattr__(empty_instance, "hash", "empty_instance_no_hash")
            cls.cache["empty_instance_no_hash"] = empty_instance
            return empty_instance
        # load data from file if file_path provided
        elif file_path is not None:
            temp_instance = object.__new__(cls)
            cls.__init__(temp_instance, file_path=file_path, **kwargs)
            content_hash = calculate_hash(file_path=file_path)
        else:
            content_hash = calculate_hash(interface_objects=data)
        cls.tmp_hash_lists.append(content_hash)

        # return cached instance if hash already exists
        if content_hash in cls.cache:
            return cls.cache[content_hash]

        # create new instance and add to cache
        instance = super().__new__(cls)
        object.__setattr__(instance, "hash", content_hash)
        cls.cache[content_hash] = instance
        return instance

    @typechecked
    def __init__(
        self,
        file_path: Path | None = None,
        dependencies: list[str] | None = None,
        vstack_pattern: list[VStackPatternElement] | None = None,
        label_filter: list[str] | None = None,
    ):
        """Initialize base attributes for all data handlers.

        This method should be called by all subclass __init__ methods using super().__init__().

        Args:
            file_path (Path | None): Path to the data file to load
            dependencies (list[str] | None): List of dependencies for this data handler.
                Only applied on first initialization; a cached (flyweight) instance
                keeps its original dependencies when re-initialized.
            vstack_pattern (list[VStackPatternElement]| None): Pattern (regex) used to stack AresSignal's
            label_filter (list[str] | None): List of signal names to filter when retrieving data
        """
        object.__setattr__(self, "_file_path", file_path)
        if not hasattr(self, "dependencies"):
            object.__setattr__(
                self, "dependencies", dependencies if dependencies is not None else []
            )
        object.__setattr__(self, "_label_filter", label_filter)
        object.__setattr__(self, "_vstack_pattern", vstack_pattern)

    @typechecked
    def get_origin_hashes(
        self,
        cache: Mapping[str, "AresDataInterface"],
        visited: set[str] | None = None,
    ) -> set[str]:
        """Return the source hashes in this object's data dependency tree.

        Args:
            cache (Mapping[str, AresDataInterface]): Cache used to resolve data
                dependencies.
            visited (set[str] | None): Hashes already visited during recursion.

        Returns:
            set[str]: Hashes of the source data objects in the dependency tree.
        """
        visited = set() if visited is None else visited

        # already visited (shared dependency or cycle) - contributes nothing new
        if self.hash in visited:
            return set()
        visited.add(self.hash)

        dependencies = [
            cache[dependency] for dependency in self.dependencies if dependency in cache
        ]

        # no resolvable dependencies - this object is a source, return its own hash
        if not dependencies:
            return {self.hash}

        # recursion step - merge the source hashes of all dependency branches
        origin_hashes: set[str] = set()
        for dependency in dependencies:
            origin_hashes.update(dependency.get_origin_hashes(cache, visited))
        return origin_hashes

    @typechecked
    def get_sources(self) -> set[str | None]:
        """Return the distinct source fields of all available signals.

        Returns:
            set[str | None]: Unique source values, including None for signals
                without a source; empty if no signals are available.
        """
        return {signal.source for signal in (self.get() or [])}

    @classmethod
    @typechecked
    def register(cls, extension: str, handler_class: type["AresDataInterface"]) -> None:
        """Register a handler for a specific file extension.

        Args:
            extension (str): File extension including dot (e.g., '.mf4')
            handler_class (type[AresDataInterface]): Handler class to use for this extension
        """
        cls._handlers[extension.lower()] = handler_class

    @classmethod
    @error_msg(
        exception_msg="Error while executing wf_element_handler in ares-data-interface.",
        log=logger,
        include_args=[
            "wf_element_value",
            "input_hash_lists",
            "output_dir",
        ],
    )
    @typechecked
    def wf_element_handler(
        cls,
        wf_element_value: DataElement,
        input_hash_lists: list[list[str]] | None = None,
        output_dir: Path | None = None,
        **kwargs,
    ):
        """Central handler method for data operations.

        Decides between _load() and save() based on mode from DataElement.

        Args:
            wf_element_value (DataElement): DataElement containing mode, file_path, and output_format
            input_hash_lists (list[list[str]] | None): Nested list of data hashes for writing operations
            output_dir (Path | None): Output directory path for writing operations
            **kwargs (Any): Additional format-specific arguments
        """

        match wf_element_value.mode:
            case "read":
                with AresProgress(
                    "Reading Data Files", total=len(wf_element_value.file_path)
                ) as progress:
                    for file_path in wf_element_value.file_path:
                        cls.create(
                            file_path=file_path,
                            label_filter=wf_element_value.label_filter,
                            vstack_pattern=wf_element_value.vstack_pattern,
                        )
                        progress.advance()

            case "write":
                if not input_hash_lists or not output_dir:
                    return

                target_extension = f".{wf_element_value.output_format}"
                target_handler_class = cls._handlers.get(target_extension)

                total_output_files = sum(
                    len(hash_list) for hash_list in input_hash_lists
                )
                with AresProgress(
                    "Writing Data Files", total=total_output_files
                ) as progress:
                    for wf_element_hash_lists in input_hash_lists:
                        for output_hash in wf_element_hash_lists:
                            if output_hash in cls.cache:
                                source_instance = cls.cache.get(output_hash)

                                data = source_instance.get(
                                    label_filter=wf_element_value.label_filter,
                                    stepsize=wf_element_value.stepsize,
                                    vstack_pattern=wf_element_value.vstack_pattern,
                                    resample_method=wf_element_value.resample_method,
                                    resample_tolerance=wf_element_value.resample_tolerance,
                                    **kwargs,
                                )

                                target_instance = target_handler_class.__new__(
                                    target_handler_class, file_path=None
                                )
                                target_handler_class.__init__(
                                    target_instance, file_path=None
                                )

                                if data is not None:
                                    target_instance.add(
                                        data=data,
                                        stepsize=wf_element_value.stepsize,
                                        **kwargs,
                                    )

                                output_path = eval_output_path(
                                    output_hash=output_hash,
                                    output_dir=output_dir,
                                    output_format=wf_element_value.output_format,
                                    wf_element_name=wf_element_value.name,
                                )

                                target_instance._save(output_path=output_path, **kwargs)
                            progress.advance()

    @classmethod
    @typechecked
    def create(
        cls,
        file_path: Path | None = None,
        vstack_pattern: list[VStackPatternElement] | None = None,
        **kwargs,
    ) -> "AresDataInterface":
        """Create data handler with automatic format detection.

        Uses file extension to select appropriate handler.
        All handlers share the same flyweight cache.

        Args:
            file_path (Path | None): Path to the data file to load. If None, defaults to MF4 handler.
            vstack_pattern (list[VStackPatternElement] | None): Pattern (regex) used to stack AresSignal's
            **kwargs (Any): Additional format-specific arguments

        Returns:
            AresDataInterface: AresDataInterface handler instance (may be cached)
        """

        if file_path is None:
            ext = ".mf4"
        else:
            ext = file_path.suffix.lower()

        handler_class = cls._handlers[ext]
        return handler_class(
            file_path=file_path, vstack_pattern=vstack_pattern, **kwargs
        )

    @staticmethod
    @typechecked
    def _filter_duplicates(data: list[AresSignal]) -> list[AresSignal]:
        """Remove duplicate signals by label, keeping the last occurrence.

        When multiple signals with the same label exist in the input list,
        only the last occurrence is retained. This ensures that later signals
        override earlier ones when merging data from multiple sources.

        Args:
            data (list[AresSignal]): List of AresSignal objects that may contain duplicates.

        Returns:
            list[AresSignal]: Deduplicated list with unique labels, preserving insertion order.
        """
        data_filtered: dict[str, AresSignal] = {}
        for signal in data:
            if signal.label in data_filtered:
                logger.debug(
                    f"Duplicate signal label '{signal.label}' found. Using later occurrence."
                )
            data_filtered[signal.label] = signal
        return list(data_filtered.values())

    def _get_origin_sources(self) -> set[str | None]:
        """Return the sources of all origin data objects of this instance.

        Returns:
            set[str | None]: Distinct signal sources found in the origin data objects.
        """
        origin_sources: set[str | None] = set()
        for origin_hash in self.get_origin_hashes(cache=self.cache):
            origin_sources.update(self.cache[origin_hash].get_sources())
        return origin_sources

    @staticmethod
    @typechecked
    def _select_by_source_priority(
        sim_data: list[AresSignal],
        source_priority: list[str] | None = None,
        exceptions: set[str | None] | None = None,
    ) -> list[AresSignal]:
        """Keep the highest-priority signal for each label.

        If no source matches the priority list, use the first signal. Only warn
        when that signal's source is not among the warning exceptions.

        Args:
            sim_data (list[AresSignal]): Signals retrieved for a simulation.
            source_priority (list[str] | None): Source names ordered from highest to
                lowest priority. If None, no priority is applied.
            exceptions (set[str | None] | None): Sources exempt from warnings when
                an unmatched signal is selected. Defaults to no exceptions.

        Returns:
            list[AresSignal]: At most one signal per label, selected using the
                configured source priority.
        """
        if source_priority is not None:
            # group signals by label; a label has several candidates if it exists in multiple sources
            signals_by_label: dict[str, list[AresSignal]] = {}
            for signal in sim_data:
                if signal.label not in signals_by_label:
                    signals_by_label[signal.label] = []
                signals_by_label[signal.label].append(signal)

            selected_signals: list[AresSignal] = []
            for label, candidates in signals_by_label.items():
                # unambiguous label - no priority decision necessary
                if len(candidates) == 1:
                    selected_signals.append(candidates[0])
                    continue

                # walk the sources from highest to lowest priority, first match wins
                selected_signal = None
                for source in source_priority:
                    for signal in candidates:
                        if signal.source == source:
                            selected_signal = signal
                            break
                    if selected_signal is not None:
                        break

                # no candidate matches the priority list - fall back to the first one
                if selected_signal is None:
                    selected_signal = candidates[0]
                    if exceptions is None or selected_signal.source not in exceptions:
                        # distinct sources in order of appearance for the warning
                        available_sources = []
                        for signal in candidates:
                            if signal.source not in available_sources:
                                available_sources.append(signal.source)
                        logger.warning(
                            f"No signal for label '{label}' matched source priority "
                            f"{source_priority}. Available sources: {available_sources}. "
                            f"Using the first signal from source '{selected_signal.source}'."
                        )

                selected_signals.append(selected_signal)

        else:
            selected_signals = sim_data

        return selected_signals

    @staticmethod
    @error_msg(
        exception_msg="Error in ares-data-interface resample function.",
        log=logger,
        include_args=["data", "stepsize", "resample_method", "resample_tolerance"],
    )
    @typechecked
    def _resample(
        data: list[AresSignal],
        stepsize: int,
        resample_method: str | None = None,
        resample_tolerance: int | None = None,
    ) -> list[AresSignal]:
        """Resample signals to a common time vector when needed.

        Args:
            data (list[AresSignal]): List of AresSignal objects to resample.
            stepsize (int): Resampling step size in milliseconds.
            resample_method (str | None): Resampling method for signals. Defaults to None.
            resample_tolerance (int | None): Maximum allowed absolute deviation in
                number of timesteps between the overlap-cut source signal and the
                generated common resample time vector. If the deviation is within
                tolerance, the samples are kept unchanged and only cut or padded at
                the end. This allows to re-simulate recordings with single dropouts
                1:1, but every dropout moves later samples one time step earlier.
                Signals without a sample in the overlap are always resampled.
                Defaults to None, which forces resampling for all signals.

        Returns:
            list[AresSignal]: List of AresSignal objects aligned to a common time vector.
        """
        if not data:
            logger.error("Resampling requires at least one input signal.")
            raise ValueError
        elif not stepsize:
            logger.error("Resampling requires a valid stepsize.")
            raise ValueError

        latest_start_time = np.float64(0.0)
        earliest_end_time = np.float64(np.inf)

        # Determine the common overlap across all signals.
        for signal in data:
            if len(signal.timestamps) > 0:
                latest_start_time = np.maximum(latest_start_time, signal.timestamps[0])
                earliest_end_time = np.minimum(earliest_end_time, signal.timestamps[-1])

        num_samples = (
            int(np.round((earliest_end_time - latest_start_time) / (stepsize / 1000.0)))
            + 1
        )
        timestamps_resample = np.linspace(
            latest_start_time,
            earliest_end_time,
            num_samples,
            dtype=np.float64,
        )
        cut_margin = 0.01 * stepsize / 1000.0

        processed_data: list[AresSignal] = []

        logger.info(
            f"Resampling '{len(data)}' signals to common time vector with, stepsize '{stepsize}', resample_method '{resample_method}', resample_tolerance '{resample_tolerance}'."
        )

        for signal in data:
            signal_cut = signal.cut(
                start=timestamps_resample[0] - cut_margin,
                end=timestamps_resample[-1] + cut_margin,
                mode="time",
            )

            sample_deviation = abs(signal_cut.shape[0] - len(timestamps_resample))

            if (
                resample_tolerance is None
                or signal_cut.shape[0] == 0
                or sample_deviation > resample_tolerance
            ):
                signal_processed = signal.resample(
                    timestamps_resampled=timestamps_resample,
                    method=resample_method,
                )

                if signal_processed is None:
                    logger.debug(
                        f"Signal '{signal_cut.label}' is not attached to resampled data since resampling was not possible."
                    )
                    continue

                if logger.isEnabledFor(logging.DEBUG) and signal_cut.shape[0] > 0:
                    AresSignal._validate_resample_accuracy(
                        signal_original=signal_cut,
                        signal_resampled=signal_processed,
                        method=resample_method,
                    )

            else:
                logger.debug(
                    f"Signal '{signal.label}' is not resampled since the deviation ('{sample_deviation}' sample(s)) is within the defined tolerance."
                )
                if signal_cut.shape[0] != len(timestamps_resample):
                    logger.warning(
                        f"Signal '{signal_cut.label}' is cut/padded to match the resample time vector. Original: '{signal_cut.shape[0]}' samples, New: '{len(timestamps_resample)}' samples."
                    )
                    if signal_cut.shape[0] > len(timestamps_resample):
                        signal_processed = signal_cut.cut(
                            start=0,
                            end=len(timestamps_resample) - 1,
                            mode="index",
                        )
                    else:  # signal_cut.shape[0] < len(timestamps_resample)
                        signal_processed = signal_cut.padding(
                            samples_to_add=len(timestamps_resample)
                            - signal_cut.shape[0],
                            pad_value=signal_cut.value[-1],
                        )
                else:
                    signal_processed = signal_cut

                signal_processed.timestamps = timestamps_resample

            processed_data.append(signal_processed)

        return processed_data

    @staticmethod
    @typechecked
    def _vstack(
        data: list[AresSignal], vstack_pattern: list[VStackPatternElement]
    ) -> list[AresSignal]:
        """Vertical stack ares-signals matching given VStackPatternElements.
        The first regex group identifies the resulting signal name. Additional
        regex groups identify stacking axes. Signals are stacked into an array
        with time as the first dimension, followed by the configured axes.
        Only signals with the same source and identical timestamps are stacked
        together. If a label occurs several times with the same source and
        timestamps, each occurrence belongs to a separate stack. A warning is logged
        if a stack is split into stacks with different signals.

        The VStackPatternElement consists of the following fields:
            - signal_name: regex pattern used to determine signals for stacking (default: group1)
            - axes: regex groups used as stacking axes (default: groups 2 onward)

        Args:
            data (list[AresSignal]): List of AresSignal objects
            vstack_pattern (list[VStackPatternElement]): list of VstackPatternElements used for stacking

        Returns:
            list[AresSignal]: Original data list with newly stacked signals appended
        """
        for vstack_element in vstack_pattern:
            pattern = re.compile(vstack_element.pattern)

            # check pattern for groups - at least 1 group necessary for stacking
            if pattern.groups == 0:
                logger.warning(
                    f"Vertical stacking for pattern '{vstack_element.pattern}' is skipped."
                    f"Pattern includes no group."
                )
                continue

            # find all matching signals
            pair_matches = [
                (signal, pattern_result)
                for signal in data
                if (pattern_result := pattern.search(signal.label))
            ]

            # no matching signals found for pattern -> skipping this pattern
            if not pair_matches:
                continue

            # iterate over groups, collect matching signals,pattern to stack in dict
            signal_stack_dict = defaultdict(lambda: {"signals": [], "patterns": []})
            label_count = defaultdict(int)
            for signal_match, pattern_match in pair_matches:
                if isinstance(vstack_element.signal_name, str):
                    group_key = vstack_element.signal_name
                elif isinstance(vstack_element.signal_name, int):
                    group_key = pattern_match.group(vstack_element.signal_name)
                else:
                    group_key = pattern_match.group(1)

                timebase = signal_match.timestamps.tobytes()
                label_key = (
                    group_key,
                    signal_match.label,
                    signal_match.source,
                    timebase,
                )
                stack_key = (
                    group_key,
                    signal_match.source,
                    timebase,
                    label_count[label_key],
                )
                label_count[label_key] += 1
                signal_stack_dict[stack_key]["signals"].append(signal_match)
                signal_stack_dict[stack_key]["patterns"].append(pattern_match)

            stack_labels = defaultdict(list)
            for (signal_name, source, *_), data_stack in signal_stack_dict.items():
                stack_labels[(signal_name, source)].append(
                    sorted(signal.label for signal in data_stack["signals"])
                )
            for (signal_name, source), labels in stack_labels.items():
                if any(stack != labels[0] for stack in labels):
                    logger.warning(
                        f"Vertical stacking of '{signal_name}' (source '{source}') is split into {len(labels)} stacks, since the signals have different timestamps or repeated labels: {labels}."
                    )

            # iterate over collected groups and stack them to combined signal
            for stack_key, data_stack in signal_stack_dict.items():
                signal_name = stack_key[0]
                signal_matches = data_stack["signals"]
                pattern_matches = data_stack["patterns"]

                # validate that all matching signals have same dimensions
                reference_signal = signal_matches[0]
                if not all(
                    [
                        signal.shape == reference_signal.shape
                        for signal in signal_matches
                    ]
                ):
                    logger.warning(
                        f"Vertical stacking could not be applied. Dimension missmatch in stack: {[signal.label for signal in signal_matches]}."
                    )
                    continue

                if pattern.groups <= 1:
                    logger.debug(
                        f"Vertical stacking applied: {signal_name} <-- {[signal.label for signal in signal_matches]}."
                    )
                    data.append(
                        AresSignal(
                            label=signal_name,
                            timestamps=reference_signal.timestamps,
                            value=np.stack(
                                [signal.value for signal in signal_matches], axis=1
                            ),
                            description=f"Stacked signal from {[signal.label for signal in signal_matches]}",
                            source=reference_signal.source,
                            unit=reference_signal.unit,
                        )
                    )
                    continue

                axis_indices = vstack_element.axes or list(range(2, pattern.groups + 1))
                axis_sizes = [
                    max(
                        int(pattern_result.group(axis_idx))
                        for pattern_result in pattern_matches
                    )
                    + 1
                    for axis_idx in axis_indices
                ]
                value_shape = reference_signal.value.shape[1:]
                stacked_array = np.full(
                    (*axis_sizes, len(reference_signal.timestamps), *value_shape),
                    np.nan,
                )

                for signal, pattern_result in zip(signal_matches, pattern_matches):
                    axis_position = tuple(
                        int(pattern_result.group(axis_idx)) for axis_idx in axis_indices
                    )
                    target = axis_position + (slice(None),)
                    if not np.all(np.isnan(stacked_array[target])):
                        logger.warning(
                            f"Vertical stacking for {signal.label} encountered a duplicate axis position."
                        )
                    stacked_array[target] = signal.value

                data.append(
                    AresSignal(
                        label=signal_name,
                        timestamps=reference_signal.timestamps,
                        value=np.moveaxis(stacked_array, len(axis_indices), 0),
                        description=f"Stacked signal from {[signal.label for signal in signal_matches]}",
                        source=reference_signal.source,
                        unit=reference_signal.unit,
                    )
                )

        return data

    @abstractmethod
    def get(
        self,
        label_filter: list[str] | None = None,
        stepsize: int | None = None,
        vstack_pattern: list[VStackPatternElement] | None = None,
        resample_method: str | None = None,
        resample_tolerance: int | None = None,
        source_priority: list[str] | None = None,
        **kwargs,
    ) -> list[AresSignal] | None:
        """Get data from the interface.

        Args:
            label_filter (list[str] | None): List of signal names to retrieve from the interface.
            stepsize (int | None): Step size for resampling signals. If None, no resampling is performed. Defaults to None.
            vstack_pattern (list[VStackPatternElement]| None): Pattern (regex) used to stack AresSignal's
            resample_method (str | None): Resampling method for signals. Defaults to None.
            resample_tolerance (int | None): Tolerance for resampling signals. Defaults to None.
            source_priority (list[str] | None): Source names ordered from highest to lowest priority.
                If given, only one signal per label is kept. The selection happens before
                resampling, so discarded duplicates do not influence the common time vector.
            **kwargs (Any): Additional format-specific arguments

        Returns:
            list[AresSignal] | None: List of all AresSignal objects stored in the interface, or None if no signals are found
        """
        pass

    @abstractmethod
    def add(self, data: list[AresSignal], **kwargs) -> None:
        """Add signals to the interface.

        Args:
            data (list[AresSignal]): List of AresSignal objects to add
            **kwargs (Any): Additional format-specific arguments
        """
        pass

    @abstractmethod
    def _save(self, output_path: Path, **kwargs) -> None:
        """Write signals to file.

        Args:
            output_path (Path): Absolute path where the data file should be written
            **kwargs (Any): Additional format-specific arguments
        """
        pass
