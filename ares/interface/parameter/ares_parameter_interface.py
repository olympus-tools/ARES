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

from abc import ABC, abstractmethod
from collections.abc import Mapping
from pathlib import Path
from typing import Any, ClassVar

from ares.interface.parameter.ares_parameter import AresParameter
from ares.pydantic_models.parameter_model import ParameterModel
from ares.pydantic_models.workflow_model import ParameterElement
from ares.utils.decorators import error_msg
from ares.utils.eval_output_path import eval_output_path
from ares.utils.hash import calculate_hash
from ares.utils.logger import create_logger
from ares.utils.progress import AresProgress
from ares.utils.typechecked_dev import typechecked_dev as typechecked

logger = create_logger(name=__name__)


class AresParamInterface(ABC):
    """Abstract base class for parameter interfaces in ARES.

    This interface defines the contract for all parameter handlers in ARES.
    Implements flyweight pattern based on content hash (sha256) to ensure
    that identical parameter sets share the same instance.

    The flyweight pattern is implemented via __new__ - identical file contents
    will automatically return the same cached instance.
    """

    cache: ClassVar[dict[str, "AresParamInterface"]] = {}
    tmp_hash_lists: ClassVar[list[str]] = []
    _handlers: ClassVar[dict[str, type["AresParamInterface"]]] = {}

    @typechecked
    def __new__(
        cls,
        file_path: Path | None = None,
        parameters: list[AresParameter] | None = None,
        **kwargs,
    ):
        """Implement flyweight pattern based on content hash.

        Creates a new instance only if the content hash doesn't exist yet.
        Otherwise returns the existing cached instance.

        Args:
            file_path (Path | None): Path to the parameter file to load
            parameters (list[AresParameter] | None): Optional list of AresParameter objects for initialization
            **kwargs (Any): Additional arguments for subclass initialization

        Returns:
            AresParamInterface: New or cached instance based on content hash
        """
        # neither file_path nor parameters provided - create uncached instance
        if file_path is None and parameters is None:
            empty_instance = super().__new__(cls)
            object.__setattr__(empty_instance, "hash", "empty_instance_no_hash")
            cls.cache["empty_instance_no_hash"] = empty_instance
            return empty_instance
        # Load parameters from file if file_path provided
        elif file_path is not None:
            temp_instance = object.__new__(cls)
            cls.__init__(temp_instance, file_path=file_path, **kwargs)
            content_hash = calculate_hash(file_path=file_path)
        else:
            content_hash = calculate_hash(interface_objects=parameters)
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
        file_path: Path | None,
        dependencies: list[str] | None = None,
        label_filter: list[str] | None = None,
        transpose: bool | None = None,
    ):
        """Initialize base attributes for all parameter handlers.

        This method should be called by all subclass __init__ methods using super().__init__().

        Args:
            file_path (Path | None): Path to the parameter file to load
            dependencies (list[str] | None): Optional list of parameter labels that this instance depends on.
                Only applied on first initialization; a cached (flyweight) instance
                keeps its original dependencies when re-initialized.
            label_filter (list[str] | None): Optional list of parameter names or patterns to filter
            transpose (bool | None): Whether to transpose 2D parameters. If None,
                parameters are not transposed by default.
        """
        object.__setattr__(self, "_file_path", file_path)
        if not hasattr(self, "dependencies"):
            object.__setattr__(
                self, "dependencies", dependencies if dependencies is not None else []
            )
        object.__setattr__(self, "_label_filter", label_filter)
        object.__setattr__(self, "_transpose", transpose)

    @typechecked
    def get_origin_hashes(
        self,
        cache: Mapping[str, "AresParamInterface"],
        visited: set[str] | None = None,
    ) -> set[str]:
        """Return the source hashes in this object's parameter dependency tree.

        Args:
            cache (Mapping[str, AresParamInterface]): Cache used to resolve parameter
                dependencies.
            visited (set[str] | None): Hashes already visited during recursion.

        Returns:
            set[str]: Hashes of the source parameter objects in the dependency tree.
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
        """Return the distinct source fields of all available parameters.

        Returns:
            set[str | None]: Unique source values, including None for parameters
                without a source; empty if no parameters are available.
        """
        return {parameter.source for parameter in (self.get() or [])}

    @classmethod
    @typechecked
    def register(
        cls, extension: str, handler_class: type["AresParamInterface"]
    ) -> None:
        """Register a handler for a specific file extension.

        Args:
            extension (str): File extension including dot (e.g., '.dcm', '.json')
            handler_class (type[AresParamInterface]): Handler class to use for this extension
        """
        cls._handlers[extension.lower()] = handler_class

    @classmethod
    @error_msg(
        exception_msg="Error while executing wf_element_handler in ares-parameter-interface.",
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
        wf_element_value: ParameterElement,
        input_hash_lists: list[list[str]] | None = None,
        output_dir: Path | None = None,
        **kwargs,
    ):
        """Central handler method for parameter operations.

        Decides between _load() and save() based on mode from ParameterElement.

        Args:
            wf_element_value (ParameterElement): ParameterElement containing mode, file_path, and output_format
            input_hash_lists (list[list[str]] | None): Nested list of parameter hashes for writing operations
            output_dir (Path | None): Output directory path for writing operations
            **kwargs (Any): Additional format-specific arguments
        """

        match wf_element_value.mode:
            case "read":
                with AresProgress(
                    "Reading Parameter Files", total=len(wf_element_value.file_path)
                ) as progress:
                    for file_path in wf_element_value.file_path:
                        cls.create(
                            file_path=file_path,
                            label_filter=wf_element_value.label_filter,
                            transpose=wf_element_value.transpose,
                            **kwargs,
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
                    "Writing Parameter Files", total=total_output_files
                ) as progress:
                    for wf_element_hash_lists in input_hash_lists:
                        for output_hash in wf_element_hash_lists:
                            if output_hash in cls.cache:
                                source_instance = cls.cache.get(output_hash)

                                parameters = source_instance.get(
                                    label_filter=wf_element_value.label_filter,
                                    transpose=wf_element_value.transpose,
                                    **kwargs,
                                )

                                target_instance = target_handler_class.__new__(
                                    target_handler_class, file_path=None
                                )
                                target_handler_class.__init__(
                                    target_instance, file_path=None
                                )

                                target_instance.add(parameters=parameters, **kwargs)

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
    def create(cls, file_path: Path | None = None, **kwargs) -> "AresParamInterface":
        """Create parameter handler with automatic format detection.

        Uses file extension to select appropriate handler.
        All handlers share the same flyweight cache.

        Args:
            file_path (Path | None): Path to the parameter file to load. If None, defaults to JSON handler.
            **kwargs (Any): Additional format-specific arguments

        Returns:
            AresParamInterface: AresParameter handler instance (may be cached)
        """
        if file_path is None:
            ext = ".json"
        else:
            ext = file_path.suffix.lower()

        handler_class = cls._handlers[ext]
        return handler_class(file_path=file_path, **kwargs)

    @staticmethod
    @error_msg(
        exception_msg="Invalid parameters in file.",
        exception_type=ValueError,
        log=logger,
        include_args=["file_path"],
    )
    @typechecked
    def _validate_parameters(
        parameters: Any, file_path: Path
    ) -> dict[str, dict[str, Any]]:
        """Validate the content of a parameter file against the ARES parameter model.

        Args:
            parameters (Any): Content of the parameter file, expected as parameters by name.
            file_path (Path): Path to the parameter file, logged if the validation fails.

        Returns:
            dict[str, dict[str, Any]]: Validated parameters by name, containing only the
                fields that are set in the file.
        """
        return ParameterModel.model_validate(parameters).model_dump(exclude_unset=True)

    @staticmethod
    @typechecked
    def _filter_duplicates(
        parameters: list[AresParameter],
    ) -> list[AresParameter]:
        """Remove duplicate parameters by label, keeping the last occurrence.

        When multiple parameters with the same label exist in the input list,
        only the last occurrence is retained. This ensures that later parameters
        override earlier ones when merging parameters from multiple sources.

        Args:
            parameters (list[AresParameter]): List of AresParameter objects that may contain duplicates.

        Returns:
            list[AresParameter]: Deduplicated list with unique labels, preserving insertion order.
        """
        parameters_filtered: dict[str, AresParameter] = {}
        for param in parameters:
            if param.label in parameters_filtered:
                logger.debug(
                    f"Duplicate parameter label '{param.label}' found. Using later occurrence."
                )
            parameters_filtered[param.label] = param
        return list(parameters_filtered.values())

    def _get_origin_sources(self) -> set[str | None]:
        """Return the sources of all origin parameter objects of this instance.

        Returns:
            set[str | None]: Distinct parameter sources found in the origin parameter objects.
        """
        origin_sources: set[str | None] = set()
        for origin_hash in self.get_origin_hashes(cache=self.cache):
            origin_sources.update(self.cache[origin_hash].get_sources())
        return origin_sources

    @staticmethod
    @typechecked
    def _select_by_source_priority(
        parameters: list[AresParameter],
        source_priority: list[str] | None = None,
        exceptions: set[str | None] | None = None,
    ) -> list[AresParameter]:
        """Keep the highest-priority parameter for each label.

        If no source matches the priority list, use the first parameter. Only warn
        when that parameter's source is not among the warning exceptions.

        Args:
            parameters (list[AresParameter]): Parameters retrieved for a simulation.
            source_priority (list[str] | None): Source names ordered from highest to
                lowest priority. If None, no priority is applied.
            exceptions (set[str | None] | None): Sources exempt from warnings when
                an unmatched parameter is selected. Defaults to no exceptions.

        Returns:
            list[AresParameter]: At most one parameter per label, selected using the
                configured source priority.
        """
        if source_priority is not None:
            # group parameters by label; a label has several candidates if it exists in multiple sources
            parameters_by_label: dict[str, list[AresParameter]] = {}
            for parameter in parameters:
                if parameter.label not in parameters_by_label:
                    parameters_by_label[parameter.label] = []
                parameters_by_label[parameter.label].append(parameter)

            selected_parameters: list[AresParameter] = []
            for label, candidates in parameters_by_label.items():
                # unambiguous label - no priority decision necessary
                if len(candidates) == 1:
                    selected_parameters.append(candidates[0])
                    continue

                # walk the sources from highest to lowest priority, first match wins
                selected_parameter = None
                for source in source_priority:
                    for parameter in candidates:
                        if parameter.source == source:
                            selected_parameter = parameter
                            break
                    if selected_parameter is not None:
                        break

                # no candidate matches the priority list - fall back to the first one
                if selected_parameter is None:
                    selected_parameter = candidates[0]
                    if (
                        exceptions is None
                        or selected_parameter.source not in exceptions
                    ):
                        # distinct sources in order of appearance for the warning
                        available_sources = []
                        for parameter in candidates:
                            if parameter.source not in available_sources:
                                available_sources.append(parameter.source)
                        logger.warning(
                            f"No parameter for label '{label}' matched source priority "
                            f"{source_priority}. Available sources: {available_sources}. "
                            f"Using the first parameter from source '{selected_parameter.source}'."
                        )

                selected_parameters.append(selected_parameter)

        else:
            selected_parameters = parameters

        return selected_parameters

    @abstractmethod
    def get(
        self, label_filter: list[str] | None = None, **kwargs
    ) -> list[AresParameter] | None:
        """Get parameters from the interface.

        Args:
            label_filter (list[str] | None): List of parameter names or pattern to retrieve from the interface.
            **kwargs (Any): Additional format-specific arguments

        Returns:
            list[AresParameter] | None: Parameters stored in the interface, or ``None``
                if no parameters are available.
        """
        pass

    @abstractmethod
    def add(self, parameters: list[AresParameter], **kwargs) -> None:
        """Add parameters to the interface.

        Args:
            parameters (list[AresParameter]): List of AresParameter objects to add
            **kwargs (Any): Additional format-specific arguments
        """
        pass

    @abstractmethod
    def _save(self, output_path: Path, **kwargs) -> None:
        """Write parameters to file.

        Args:
            output_path (Path): Absolute path where the parameter file should be written
            **kwargs (Any): Additional format-specific arguments
        """
        pass
