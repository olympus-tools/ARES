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

import json
from pathlib import Path
from typing import override

import numpy as np

from ares.interface.parameter.ares_parameter import AresParameter
from ares.interface.parameter.ares_parameter_interface import AresParamInterface
from ares.pydantic_models.parameter_model import ParameterModel
from ares.utils.decorators import error_msg, safely_run
from ares.utils.logger import create_logger
from ares.utils.resolve_label_filter import resolve_label_filter
from ares.utils.typechecked_dev import typechecked_dev as typechecked

logger = create_logger(name=__name__)


class JSONParamHandler(AresParamInterface):
    """JSON AresParameter interface for ARES ParameterHandler.

    This class provides ARES-specific interface functionality for JSON parameter files,
    allowing seamless integration into ARES workflows with flyweight pattern
    based on content hash.

    Implements flyweight pattern via __new__ - identical JSON files
    will automatically return the same cached instance.
    """

    @error_msg(
        exception_msg="Error in jsonparam-handler init function.",
        exception_type=ValueError,
        log=logger,
        include_args=["file_path"],
        exception_map={FileNotFoundError: "JSON parameter file not found."},
    )
    @typechecked
    def __init__(
        self,
        file_path: Path | None = None,
        parameters: list[AresParameter] | None = None,
        label_filter: list[str] | None = None,
        transpose: bool | None = None,
        **kwargs,
    ):
        """Initialize JSONParamHandler from file or parameter list.

        Args:
            file_path (Path | None): Optional absolute path to the JSON file to load
            parameters (list[AresParameter] | None): Optional list of AresParameter objects to initialize with
            label_filter (list[str] | None): Optional list of parameter names or patterns to filter
            transpose (bool | None): Whether to transpose 2D parameters. If None,
                parameters are not transposed by default.
            **kwargs (Any): Additional arguments.
                - dependencies (list[str]): Optional list of parameter labels that this instance depends on
        """
        super().__init__(
            file_path=file_path,
            dependencies=kwargs.pop("dependencies", None),
            label_filter=label_filter,
            transpose=transpose,
        )
        self.parameter: ParameterModel = ParameterModel({})

        if file_path:
            with open(file_path, "r", encoding="utf-8") as f:
                self.parameter = ParameterModel.model_validate(json.load(f))
        elif parameters:
            self.add(parameters)

    @override
    @safely_run(
        default_return=None,
        exception_msg="For some reason the .json parameter file could not be saved.",
        log=logger,
        include_args=["output_path"],
    )
    @typechecked
    def _save(self, output_path: Path, **kwargs) -> None:
        """Write parameters to JSON file.

        Args:
            output_path (Path): Absolute path where the JSON file should be written.
            **kwargs (Any): Additional format-specific arguments
                - indent (int): Number of spaces for indentation (default: 2)
                - ensure_ascii (bool): Escape non-ASCII characters (default: False)
        """
        indent = kwargs.get("indent", 2)
        ensure_ascii = kwargs.get("ensure_ascii", False)

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(
                self.parameter.model_dump(exclude_unset=True),
                f,
                indent=indent,
                ensure_ascii=ensure_ascii,
                sort_keys=True,
            )

        logger.info(f"Successfully saved json parameter file: {output_path.resolve()}")

    @override
    @error_msg(
        exception_msg="Error in jsonparam-handler get function.",
        log=logger,
        include_args=["label_filter", "transpose"],
    )
    @typechecked
    def get(
        self,
        label_filter: list[str] | None = None,
        transpose: bool | None = None,
        **kwargs,
    ) -> list[AresParameter] | None:
        """Get parameters from the JSON interface.

        Converts the internal parameter model to a list of AresParameter objects.

        Args:
            label_filter (list[str] | None): List of parameter names or pattern to retrieve from the interface.
                If None, all parameters are returned. Defaults to None.
            transpose (bool | None): Whether to transpose 2D parameters. If None,
                the value from initialization is used.
            **kwargs (Any): Additional format-specific arguments

        Returns:
            list[AresParameter] | None: List of AresParameter objects, or None if no parameters were found
        """

        label_filter = self._label_filter if label_filter is None else label_filter

        if label_filter:
            label_filter = resolve_label_filter(
                label_filter=label_filter,
                available_elements=list(self.parameter.keys()),
            )

            parameter_tmp = ParameterModel(
                {
                    parameter_name: parameter_value
                    for parameter_name, parameter_value in self.parameter.items()
                    if parameter_name in label_filter
                }
            )
        else:
            parameter_tmp = self.parameter

        transpose = self._transpose if transpose is None else transpose

        if not transpose:
            result = [
                AresParameter(
                    label=parameter_name,
                    value=parameter_value.value,
                    name_breakpoints_1=parameter_value.name_breakpoints_1,
                    name_breakpoints_2=parameter_value.name_breakpoints_2,
                    source="ARES_DEFAULT_SOURCE",
                    description=parameter_value.description,
                    unit=parameter_value.unit,
                )
                for parameter_name, parameter_value in parameter_tmp.items()
            ]
        else:
            result = []
            for parameter_name, parameter_value in parameter_tmp.items():
                value = np.array(parameter_value.value)
                name_breakpoints_1 = parameter_value.name_breakpoints_1
                name_breakpoints_2 = parameter_value.name_breakpoints_2
                if value.ndim == 2:
                    value = value.T
                    name_breakpoints_1, name_breakpoints_2 = (
                        name_breakpoints_2,
                        name_breakpoints_1,
                    )
                result.append(
                    AresParameter(
                        label=parameter_name,
                        value=value,
                        name_breakpoints_1=name_breakpoints_1,
                        name_breakpoints_2=name_breakpoints_2,
                        source="ARES_DEFAULT_SOURCE",
                        description=parameter_value.description,
                        unit=parameter_value.unit,
                    )
                )

        return result if result else None

    @override
    @error_msg(
        exception_msg="Error in jsonparam-handler add function.",
        exception_type=ValueError,
        log=logger,
        include_args=["parameters"],
    )
    @typechecked
    def add(self, parameters: list[AresParameter], **kwargs) -> None:
        """Add parameters to the JSON interface.

        Converts AresParameter objects to parameter definitions and updates
        the internal parameter model. Updates the instance hash after addition.

        Duplicate parameter labels are automatically removed, keeping the last occurrence.

        Args:
            parameters (list[AresParameter]): List of AresParameter objects to add to the interface
            **kwargs (Any): Additional format-specific arguments (unused)
        """
        parameters = AresParamInterface._filter_duplicates(parameters=parameters)
        new_parameter = ParameterModel.model_validate(
            {
                param.label: {
                    "description": param.description,
                    "name_breakpoints_1": param.name_breakpoints_1,
                    "name_breakpoints_2": param.name_breakpoints_2,
                    "source": "ARES_DEFAULT_SOURCE",
                    "unit": param.unit,
                    "value": param.value.tolist(),
                }
                for param in parameters
            }
        )
        for label, definition in new_parameter.items():
            self.parameter[label] = definition
