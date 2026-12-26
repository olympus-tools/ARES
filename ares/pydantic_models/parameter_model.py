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

"""
parameter_model.py

Central definition of a parameter in ARES. All parameter files (DCM and JSON) are
validated against these Pydantic models when they are loaded.
"""

from collections.abc import ItemsView, KeysView, ValuesView
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    RootModel,
    ValidationError,
    ValidatorFunctionWrapHandler,
    field_validator,
)

from ares.utils.typechecked_dev import typechecked_dev as typechecked

type ScalarValue = bool | int | float | str
type ParameterValue = ScalarValue | list[ScalarValue] | list[list[ScalarValue]]


class ParameterDefinition(BaseModel):
    """Pydantic model for a single parameter, independent of the file format.

    Attributes:
        value (ParameterValue): Scalar, 1D list or 2D list. Maps are stored as
            `value[x][y]`.
        description (str | None): Textual description.
        unit (str | None): Physical unit.
        source (str | None): Origin of the parameter.
        name_breakpoints_1 (str | None): Name of the first breakpoint axis.
        name_breakpoints_2 (str | None): Name of the second breakpoint axis.
        dcm_keyword (str | None): Keyword of the parameter in a DCM file.
    """

    model_config = ConfigDict(extra="forbid")

    value: ParameterValue
    description: str | None = None
    unit: str | None = None
    source: str | None = None
    name_breakpoints_1: str | None = None
    name_breakpoints_2: str | None = None
    dcm_keyword: str | None = None

    @field_validator("value", mode="wrap")
    @classmethod
    @typechecked
    def _validate_value(cls, value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
        """Validate the value and report a single, readable error.

        The errors of all union members and list items are replaced by one error.
        Rows of different lengths are rejected, because they are no valid 2D array.

        Args:
            value (Any): Value to validate.
            handler (ValidatorFunctionWrapHandler): Default validation of the field.

        Returns:
            Any: The validated value.
        """
        try:
            result = handler(value)
        except ValidationError as e:
            raise ValueError(
                "must be a scalar, a 1D list or a 2D list of numbers, texts or booleans"
            ) from e

        if isinstance(result, list):
            row_lengths = {len(row) for row in result if isinstance(row, list)}
            if len(row_lengths) > 1:
                raise ValueError("all rows of a 2D list must have the same length")
        return result


class ParameterModel(RootModel[dict[str, ParameterDefinition]]):
    """Pydantic root model for a parameter set: parameter definitions by name."""

    @typechecked
    def items(self) -> ItemsView[str, ParameterDefinition]:
        """Return parameter name-definition pairs.

        Returns:
            ItemsView[str, ParameterDefinition]: A view of all name-definition pairs.
        """
        return self.root.items()

    @typechecked
    def keys(self) -> KeysView[str]:
        """Return the parameter names.

        Returns:
            KeysView[str]: A view of all parameter names.
        """
        return self.root.keys()

    @typechecked
    def values(self) -> ValuesView[ParameterDefinition]:
        """Return the parameter definitions.

        Returns:
            ValuesView[ParameterDefinition]: A view of all parameter definitions.
        """
        return self.root.values()

    @typechecked
    def __getitem__(self, key: str) -> ParameterDefinition:
        """Return the parameter definition with the given name.

        Args:
            key (str): The name of the parameter.

        Returns:
            ParameterDefinition: The parameter definition associated with the key.
        """
        return self.root[key]

    @typechecked
    def __setitem__(self, key: str, value: ParameterDefinition) -> None:
        """Set or replace a parameter definition by name.

        Args:
            key (str): The name of the parameter.
            value (ParameterDefinition): The parameter definition to store.
        """
        self.root[key] = value
