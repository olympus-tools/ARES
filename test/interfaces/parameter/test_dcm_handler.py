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

from pathlib import Path

import numpy as np
import pytest
from dcmi.core.dcmi import DCMI

from ares.interface.parameter.ares_parameter import AresParameter
from ares.interface.parameter.ares_parameter_interface import AresParamInterface
from ares.interface.parameter.dcm_handler import DCMHandler
from ares.pydantic_models.parameter_model import ParameterModel
from ares.pydantic_models.workflow_model import ParameterElement

EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "parameter"


@pytest.fixture(autouse=True)
def clear_cache():
    """Clear the flyweight cache before each test."""
    AresParamInterface.cache.clear()
    AresParamInterface.tmp_hash_lists.clear()
    yield


def _save_and_read(
    parameters: list[AresParameter], output_path: Path
) -> dict[str, dict]:
    """Add parameters to an empty handler, save them, and read the file."""
    handler = DCMHandler(file_path=None)
    handler.add(parameters=parameters)
    handler._save(output_path=output_path, meta_data={})
    return DCMHandler(file_path=output_path).parameter.model_dump()


class TestDCMHandlerInit:
    """Tests for loading and validating dcm files."""

    @pytest.mark.parametrize(
        "file_name", ["parameterset_example_1.dcm", "parameterset_example_2.dcm"]
    )
    def test_init_keeps_dcmi_content(self, file_name):
        """The validation accepts all fields of DCMI and does not change them.

        Args:
            file_name (str): Name of the example file.
        """
        file_path = EXAMPLES / file_name
        expected = DCMI(file_path=file_path).parameter
        assert expected
        result = DCMHandler(file_path=file_path).parameter
        assert isinstance(result, ParameterModel)
        assert result.model_dump(exclude_unset=True) == expected

    def test_init_missing_value_raises(self, tmp_path):
        """A parameter without value is rejected, naming the parameter and the file.

        Args:
            tmp_path (Path): Temporary directory for the parameter file.
        """
        file_path = tmp_path / "params.dcm"
        file_path.write_text('FESTWERT gain\n  EINHEIT_W "Nm"\nEND\n')
        with pytest.raises(ValueError, match="gain") as exc_info:
            DCMHandler(file_path=file_path)
        assert str(file_path) in str(exc_info.value)


class TestDCMHandlerSave:
    """Tests for writing parameters that were added with the add function."""

    @pytest.mark.parametrize("transpose", [False, True])
    @pytest.mark.parametrize(
        "file_name", ["parameterset_example_1.dcm", "parameterset_example_2.dcm"]
    )
    def test_save_example(self, tmp_path, file_name, transpose):
        """All parameters of a dcm file are the same after writing them again."""
        parameters = DCMHandler(file_path=EXAMPLES / file_name).get(transpose=transpose)
        result = _save_and_read(parameters, tmp_path / "output.dcm")

        def axis_value(source, name):
            return source[name]["value"] if name else None

        expected = {
            p.label: {
                "value": p.value.tolist(),
                "unit": p.unit,
                "name_breakpoints_1": p.name_breakpoints_1,
                "name_breakpoints_2": p.name_breakpoints_2,
            }
            for p in parameters
        }
        assert set(result) == set(expected)
        for label, parameter in expected.items():
            if "_static_breakpoints_" in label:
                continue
            assert result[label]["value"] == parameter["value"], label
            assert result[label].get("unit") == parameter["unit"], label
            for axis in ("name_breakpoints_1", "name_breakpoints_2"):
                assert axis_value(result, result[label].get(axis)) == axis_value(
                    expected, parameter[axis]
                ), label

    @pytest.mark.parametrize(
        "value, axes, expected",
        [
            (1.5, (None, None), "FESTWERT"),
            ("text", (None, None), "TEXTSTRING"),
            ([1.0, 2.0], (None, None), "FESTWERTEBLOCK"),
            ([[1.0, 2.0]], (None, None), "FESTWERTEBLOCK"),
            ([1.0, 2.0], ("ax", None), "GRUPPENKENNLINIE"),
            ([[1.0], [2.0]], ("ax", "ay"), "GRUPPENKENNFELD"),
        ],
    )
    def test_save_derives_keyword(self, tmp_path, value, axes, expected):
        """The DCM keyword matches the dimensions and axes of the parameter."""
        parameters = [
            AresParameter("p1", value, *axes),
            AresParameter("ax", np.array([1.0, 2.0])),
            AresParameter("ay", np.array([5.0])),
        ]
        result = _save_and_read(parameters, tmp_path / "output.dcm")
        assert result["p1"]["dcm_keyword"] == expected
        assert result["p1"]["value"] == value

    def test_add_unsupported_dimensions_raises(self):
        """An invalid value is rejected, naming the parameter, and nothing is added."""
        handler = DCMHandler(file_path=None)
        parameters = [
            AresParameter(label="good", value=np.array(1.0)),
            AresParameter(label="bad", value=np.zeros((2, 2, 2))),
        ]
        with pytest.raises(ValueError, match="must be a scalar") as exc_info:
            handler.add(parameters=parameters)
        assert "\nbad.value\n" in str(exc_info.value)
        assert not handler.parameter.keys()


class TestDCMHandlerTranspose:
    """Tests for the transpose option of workflow elements."""

    @pytest.mark.parametrize(
        "read, write, expected",
        [
            ({}, {}, (11, 14)),
            ({"transpose": True}, {}, (14, 11)),
            ({}, {"transpose": True}, (14, 11)),
            ({"transpose": True}, {"transpose": False}, (11, 14)),
        ],
        ids=["default", "read", "write", "write_overrides_read"],
    )
    def test_wf_element_handler_transpose(self, tmp_path, read, write, expected):
        """The write element uses the setting of the read element if it has none."""
        read_element = ParameterElement(
            mode="read", file_path=[EXAMPLES / "parameterset_example_1.dcm"], **read
        )
        AresParamInterface.wf_element_handler(read_element)

        write_element = ParameterElement(
            name="output",
            mode="write",
            parameter=["input"],
            output_format="dcm",
            **write,
        )
        AresParamInterface.wf_element_handler(
            write_element,
            input_hash_lists=[list(AresParamInterface.cache)],
            output_dir=tmp_path,
            meta_data={},
        )

        (output_path,) = tmp_path.glob("*.dcm")
        parameters = {p.label: p for p in DCMHandler(file_path=output_path).get()}
        assert parameters["Ladedruck_Kennfeld"].shape == expected
