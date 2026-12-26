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

import pytest
from pydantic import ValidationError

from ares.pydantic_models.parameter_model import ParameterDefinition


# TEST: ParameterDefinition
@pytest.mark.parametrize(
    "value",
    [True, 1, 1.5, "1.5", [], [1, 2.5, "text"], [[1, 2.0], [3.5, 4]], [[True, False]]],
)
def test_parameterdefinition_keeps_value(value):
    """Supported values are neither changed nor converted to another type.

    Args:
        value (Any): Supported parameter value.
    """
    result = ParameterDefinition(value=value).value
    assert repr(result) == repr(value)


@pytest.mark.parametrize("value", [None, {}, [None], [1, [2]], [[[1]]]])
def test_parameterdefinition_invalid_value_gives_single_error(value):
    """Unsupported values are rejected with one readable error.

    Args:
        value (Any): Unsupported parameter value.
    """
    with pytest.raises(ValidationError, match="must be a scalar") as exc_info:
        ParameterDefinition(value=value)
    assert exc_info.value.error_count() == 1


@pytest.mark.parametrize("value", [[[1, 2], [3]], [[1, 2], []]])
def test_parameterdefinition_uneven_rows_raises(value):
    """2D lists with rows of different lengths are rejected with one readable error.

    Args:
        value (list[list[int]]): 2D list with rows of different lengths.
    """
    with pytest.raises(ValidationError, match="must have the same length") as exc_info:
        ParameterDefinition(value=value)
    assert exc_info.value.error_count() == 1
