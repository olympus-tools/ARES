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

from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    RootModel,
    ValidationError,
    ValidatorFunctionWrapHandler,
    field_validator,
)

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

    # unknown fields are rejected, otherwise typos in optional fields stay unnoticed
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
    def _summarize_value_errors(
        cls, value: Any, handler: ValidatorFunctionWrapHandler
    ) -> Any:
        """Replace the errors of all union members and list items by a single one.

        Args:
            value (Any): Value to validate.
            handler (ValidatorFunctionWrapHandler): Default validation of the field.

        Returns:
            Any: The validated value.
        """
        try:
            return handler(value)
        except ValidationError as e:
            raise ValueError(
                "must be a scalar, a 1D list or a 2D list of numbers, texts or booleans"
            ) from e


class ParameterModel(RootModel[dict[str, ParameterDefinition]]):
    """Pydantic root model for a parameter set: parameter definitions by name."""
