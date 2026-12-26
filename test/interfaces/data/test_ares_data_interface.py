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
from dataclasses import dataclass
from unittest.mock import MagicMock

import numpy as np
import pytest

from ares.interface.data.ares_data_interface import AresDataInterface
from ares.interface.data.ares_data_interface import logger as data_interface_logger
from ares.interface.data.ares_signal import AresSignal
from ares.plugins.merge.merge import get_common_source_hash_combinations
from ares.pydantic_models.workflow_model import DataElement, VStackPatternElement
from ares.utils.hash import calculate_hash


class ConcreteDataInterface(AresDataInterface):
    """Concrete implementation of AresDataInterface for testing."""

    def __init__(
        self,
        file_path=None,
        data=None,
        dependencies=None,
        vstack_pattern=None,
        label_filter=None,
        **kwargs,
    ):
        super().__init__(
            file_path=file_path,
            dependencies=dependencies,
            vstack_pattern=vstack_pattern,
            label_filter=label_filter,
        )
        self._data = data if data else []

    def get(self, label_filter=None, stepsize=None, vstack_pattern=None, **kwargs):
        result = self._data.copy()
        if label_filter:
            result = [s for s in result if s.label in label_filter]
        if vstack_pattern:
            result = self._vstack(data=result, vstack_pattern=vstack_pattern)
        if stepsize:
            result = self._resample(data=result, stepsize=stepsize)
        return result if result else None

    def add(self, data, **kwargs):
        self._data.extend(data)

    def _save(self, output_path, **kwargs):
        pass


@pytest.fixture(autouse=True)
def clear_cache():
    """Clear the flyweight cache before each test."""
    AresDataInterface.cache.clear()
    AresDataInterface.tmp_hash_lists.clear()
    ConcreteDataInterface.cache.clear()
    ConcreteDataInterface.tmp_hash_lists.clear()
    yield


@dataclass
class _SignalWithUnsupportedField(AresSignal):
    """AresSignal subclass with an extra non-hashable field type."""

    counter: int = 0


class TestAresDataInterfaceNew:
    """Tests for the __new__ method (flyweight pattern)."""

    def test_new_no_args_creates_uncached_instance(self):
        instance = ConcreteDataInterface()
        assert instance.hash == "empty_instance_no_hash"
        assert AresDataInterface.cache["empty_instance_no_hash"] is instance

    def test_new_with_data_creates_new_instance(self):
        signal = AresSignal(
            label="test",
            timestamps=np.array([0.0, 1.0], dtype=np.float32),
            value=np.array([1, 2], dtype=np.int64),
        )
        instance1 = ConcreteDataInterface(data=[signal])
        instance2 = ConcreteDataInterface(data=[signal])
        assert instance1 is instance2

    def test_new_with_file_path_creates_instance(self, tmp_path):
        test_file = tmp_path / "test.file"
        test_file.write_bytes(b"test content")

        instance = ConcreteDataInterface(file_path=test_file)
        assert instance.hash != "empty_instance_no_hash"
        assert instance.hash in AresDataInterface.cache


class TestAresDataInterfaceInit:
    """Tests for the __init__ method."""

    def test_init_with_defaults(self):
        instance = ConcreteDataInterface()
        assert instance._file_path is None
        assert instance.dependencies == []
        assert instance._label_filter is None
        assert instance._vstack_pattern is None

    def test_init_with_values(self, tmp_path):
        test_file = tmp_path / "test.mf4"
        test_file.write_bytes(b"test content")
        deps = ["dep1", "dep2"]
        vstack = [VStackPatternElement(pattern="test_(.*)")]
        instance = ConcreteDataInterface(
            file_path=test_file,
            dependencies=deps,
            vstack_pattern=vstack,
            label_filter=["signal1"],
        )
        assert instance._file_path == test_file
        assert instance.dependencies == deps
        assert instance._label_filter == ["signal1"]
        assert instance._vstack_pattern == vstack


class TestAresDataInterfaceRegister:
    """Tests for the register class method."""

    def test_register_handler(self):
        ConcreteDataInterface.register(".test", ConcreteDataInterface)
        assert ".test" in ConcreteDataInterface._handlers
        assert ConcreteDataInterface._handlers[".test"] is ConcreteDataInterface


class TestAresDataInterfaceCreate:
    """Tests for the create class method."""

    def test_create_with_none_file_path(self):
        ConcreteDataInterface.register(".mf4", ConcreteDataInterface)
        instance = ConcreteDataInterface.create()
        assert isinstance(instance, ConcreteDataInterface)

    def test_create_with_file_path(self, tmp_path):
        test_file = tmp_path / "test.mf4"
        test_file.touch()
        ConcreteDataInterface.register(".mf4", ConcreteDataInterface)
        instance = ConcreteDataInterface.create(file_path=test_file)
        assert isinstance(instance, ConcreteDataInterface)

    def test_create_with_unregistered_extension(self, tmp_path):
        test_file = tmp_path / "test.xyz"
        test_file.touch()
        with pytest.raises(KeyError):
            ConcreteDataInterface.create(file_path=test_file)


class TestAresDataInterfaceCalculateHash:
    """Tests for the calculate_hash utility function."""

    def test_calculate_hash_from_file(self, tmp_path):
        test_file = tmp_path / "test.file"
        test_file.write_bytes(b"test content")
        hash_result = calculate_hash(file_path=test_file)
        assert isinstance(hash_result, str)
        assert len(hash_result) == 64
        assert (
            hash_result
            == "6ae8a75555209fd6c44157c0aed8016e763ff435a19cf186f76863140143ff72"
        )

    def test_calculate_hash_from_signals(self):
        signal = AresSignal(
            label="a",
            timestamps=np.array([0.0, 1.0], dtype=np.float32),
            value=np.array([1.0, 2.0], dtype=np.float32),
        )
        hash_result = calculate_hash(interface_objects=[signal])
        assert isinstance(hash_result, str)
        assert len(hash_result) == 64
        assert (
            hash_result
            == "fbd1ffa8274c8a6e8d39ea8b91eb7e92cfa852c522c6d574482c8dcefd0e5825"
        )

    def test_calculate_hash_no_args_raises(self):
        with pytest.raises(ValueError):
            calculate_hash()

    def test_calculate_hash_consistency(self, tmp_path):
        test_file = tmp_path / "test.file"
        test_file.write_bytes(b"test content test")
        hash1 = calculate_hash(file_path=test_file)
        hash2 = calculate_hash(file_path=test_file)
        assert hash1 == hash2

    def test_calculate_hash_empty_signal_list(self):
        hash_result = calculate_hash(interface_objects=[])
        assert isinstance(hash_result, str)
        assert len(hash_result) == 64
        assert calculate_hash(interface_objects=[]) == hash_result

    def test_calculate_hash_optional_fields_influence_hash(self):
        signal = AresSignal(
            label="a",
            timestamps=np.array([0.0, 1.0], dtype=np.float32),
            value=np.array([1.0, 2.0], dtype=np.float32),
        )
        signal_unit = AresSignal(
            label="a",
            timestamps=np.array([0.0, 1.0], dtype=np.float32),
            value=np.array([1.0, 2.0], dtype=np.float32),
            unit="m/s",
        )
        assert calculate_hash(interface_objects=[signal]) != calculate_hash(
            interface_objects=[signal_unit]
        )

    def test_calculate_hash_unsupported_field_type_raises(self):
        signal = _SignalWithUnsupportedField(
            label="a",
            timestamps=np.array([0.0, 1.0], dtype=np.float32),
            value=np.array([1.0, 2.0], dtype=np.float32),
        )
        with pytest.raises(TypeError):
            calculate_hash(interface_objects=[signal])


class TestAresDataInterfaceFilterDeduplicates:
    """Tests for the _filter_duplicates static method."""

    def test_filter_no_duplicates(self):
        signals = [
            AresSignal(
                label="sig1",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([1, 2], dtype=np.int64),
            ),
            AresSignal(
                label="sig2",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([3, 4], dtype=np.int64),
            ),
        ]
        result = AresDataInterface._filter_duplicates(signals)
        assert len(result) == 2
        assert [s.label for s in result] == ["sig1", "sig2"]

    def test_filter_with_duplicates_keeps_last(self):
        signals = [
            AresSignal(
                label="sig1",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([1, 2], dtype=np.int64),
            ),
            AresSignal(
                label="sig1",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([99, 100], dtype=np.int64),
            ),
        ]
        result = AresDataInterface._filter_duplicates(signals)
        assert len(result) == 1
        assert result[0].label == "sig1"
        assert np.array_equal(result[0].value, np.array([99, 100], dtype=np.int64))

    def test_filter_empty_list(self):
        result = AresDataInterface._filter_duplicates([])
        assert result == []


class TestAresDataInterfaceResample:
    """Tests for the _resample static method."""

    def test_resample_basic(self):
        signals = [
            AresSignal(
                label="sig1",
                timestamps=np.array([0.0, 0.5, 1.0, 1.5, 2.0], dtype=np.float32),
                value=np.array([0.0, 0.5, 1.0, 1.5, 2.0], dtype=np.float32),
            )
        ]
        result = AresDataInterface._resample(signals, stepsize=500)
        assert len(result) == 1
        assert len(result[0].timestamps) > 0

    def test_resample_multiple_signals(self):
        signals = [
            AresSignal(
                label="sig1",
                timestamps=np.array([0.0, 1.0, 2.0], dtype=np.float32),
                value=np.array([1.0, 2.0, 3.0], dtype=np.float32),
            ),
            AresSignal(
                label="sig2",
                timestamps=np.array([0.0, 1.0, 2.0], dtype=np.float32),
                value=np.array([4.0, 5.0, 6.0], dtype=np.float32),
            ),
        ]
        result = AresDataInterface._resample(signals, stepsize=1000)
        assert len(result) == 2
        assert np.array_equal(result[0].timestamps, result[1].timestamps)

    def test_resample_empty_signal_list(self):
        with pytest.raises(ValueError):
            AresDataInterface._resample([], stepsize=100)


class TestAresDataInterfaceVstack:
    """Tests for the _vstack static method."""

    def test_vstack_1d_to_2d_no_groups(self):
        signals = [
            AresSignal(
                label="sig1",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([1.0, 2.0], dtype=np.float32),
            )
        ]
        pattern = [VStackPatternElement(pattern="nomatch")]
        result = AresDataInterface._vstack(signals, pattern)
        assert len(result) == 1

    def test_vstack_1d_to_2d_single_group(self):
        signals = [
            AresSignal(
                label="data_0",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([1.0, 2.0], dtype=np.float32),
            ),
            AresSignal(
                label="data_1",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([3.0, 4.0], dtype=np.float32),
            ),
        ]
        pattern = [VStackPatternElement(pattern="data_(\\d+)", signal_name="data")]
        result = AresDataInterface._vstack(signals, pattern)
        assert len(result) == 3
        stacked_signal = result[-1]
        assert stacked_signal.label == "data"
        assert stacked_signal.value.shape == (2, 2)

    def test_vstack_1d_to_2d_two_groups_with_axis(self):
        signals = [
            AresSignal(
                label="matrix_0",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([1.0, 2.0], dtype=np.float32),
            ),
            AresSignal(
                label="matrix_1",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([3.0, 4.0], dtype=np.float32),
            ),
        ]
        pattern = [
            VStackPatternElement(pattern="(matrix)_(\\d+)", signal_name=1, axes=[2])
        ]
        result = AresDataInterface._vstack(signals, pattern)
        assert len(result) == 3
        stacked_signal = result[-1]
        assert stacked_signal.value.shape == (2, 2)

    def test_vstack_1d_to_3d_three_groups(self):
        signals = [
            AresSignal(
                label="mat_0_0",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([1.0, 2.0], dtype=np.float32),
            ),
            AresSignal(
                label="mat_0_1",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([3.0, 4.0], dtype=np.float32),
            ),
            AresSignal(
                label="mat_1_0",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([5.0, 6.0], dtype=np.float32),
            ),
            AresSignal(
                label="mat_1_1",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([7.0, 8.0], dtype=np.float32),
            ),
        ]
        pattern = [
            VStackPatternElement(
                pattern="(mat)_(\\d+)_(\\d+)", signal_name=1, axes=[2, 3]
            )
        ]
        result = AresDataInterface._vstack(signals, pattern)
        assert len(result) == 5
        stacked_signal = result[-1]
        assert stacked_signal.value.shape == (2, 2, 2)

    def test_vstack_multiple_axes(self):
        """Test stacking signals into an array with three configured axes."""
        timestamps = np.array([0.0, 1.0], dtype=np.float32)
        signals = [
            AresSignal(
                label=f"cube_{axis_1}_{axis_2}_{axis_3}",
                timestamps=timestamps,
                value=np.full(2, axis_1 + axis_2 + axis_3, dtype=np.float32),
            )
            for axis_1 in range(2)
            for axis_2 in range(3)
            for axis_3 in range(4)
        ]

        pattern = [
            VStackPatternElement(
                pattern=r"(cube)_(\d+)_(\d+)_(\d+)",
                signal_name=1,
                axes=[2, 3, 4],
            )
        ]
        result = AresDataInterface._vstack(signals, pattern)

        assert result[-1].value.shape == (2, 2, 3, 4)

    def test_vstack_dimension_mismatch_skipped(self):
        signals = [
            AresSignal(
                label="data_0",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([1.0, 2.0], dtype=np.float32),
            ),
            AresSignal(
                label="data_1",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([[3.0, 4.0], [5.0, 6.0]], dtype=np.float32),
            ),
        ]
        pattern = [VStackPatternElement(pattern="data_(\\d+)", signal_name="data")]
        result = AresDataInterface._vstack(signals, pattern)
        assert len(result) == 2

    def test_vstack_no_matching_signals(self):
        signals = [
            AresSignal(
                label="data_0",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([1.0, 2.0], dtype=np.float32),
            ),
            AresSignal(
                label="data_1",
                timestamps=np.array([0.0, 1.0, 2.0], dtype=np.float32),
                value=np.array([3.0, 4.0, 5.0], dtype=np.float32),
            ),
        ]
        pattern = [VStackPatternElement(pattern="(nodata_\\d+)")]
        result = AresDataInterface._vstack(signals, pattern)
        assert len(result) == 2


class TestAresDataInterfaceWfElementHandler:
    """Tests for the wf_element_handler class method."""

    def test_wf_element_handler_read_mode(self, tmp_path):
        test_file = tmp_path / "test.mf4"
        test_file.touch()
        ConcreteDataInterface.register(".mf4", ConcreteDataInterface)

        wf_element = DataElement(
            mode="read",
            file_path=[test_file],
            label_filter=None,
            vstack_pattern=None,
        )
        AresDataInterface.wf_element_handler(wf_element)

    def test_wf_element_handler_write_mode_no_input(self):
        wf_element = DataElement(
            mode="write",
            data=["hash1"],
            output_format="mf4",
        )
        result = AresDataInterface.wf_element_handler(
            wf_element, input_hash_list=None, output_dir=None
        )
        assert result is None

    def test_wf_element_handler_write_mode_with_data(self, tmp_path):
        ConcreteDataInterface.register(".mf4", ConcreteDataInterface)
        signal = AresSignal(
            label="test_sig",
            timestamps=np.array([0.0, 1.0], dtype=np.float32),
            value=np.array([1, 2], dtype=np.int64),
        )
        instance = ConcreteDataInterface(data=[signal])
        output_hash = instance.hash

        wf_element = DataElement(
            mode="write",
            data=["test"],
            output_format="mf4",
        )
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        AresDataInterface.wf_element_handler(
            wf_element,
            input_hash_list=[[output_hash]],
            output_dir=output_dir,
        )

    def test_wf_element_handler_write_mode_tracks_each_data_file(
        self, tmp_path, monkeypatch
    ):
        ConcreteDataInterface.register(".mf4", ConcreteDataInterface)
        signal = AresSignal(
            label="test_sig",
            timestamps=np.array([0.0, 1.0], dtype=np.float32),
            value=np.array([1, 2], dtype=np.int64),
        )
        instance = ConcreteDataInterface(data=[signal])
        output_hash = instance.hash

        wf_element = DataElement(
            mode="write",
            data=["test"],
            output_format="mf4",
        )
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        progress = MagicMock()
        progress.__enter__.return_value = progress
        progress_factory = MagicMock(return_value=progress)
        monkeypatch.setattr(
            "ares.interface.data.ares_data_interface.AresProgress", progress_factory
        )

        AresDataInterface.wf_element_handler(
            wf_element,
            input_hash_lists=[[output_hash, output_hash]],
            output_dir=output_dir,
        )

        progress_factory.assert_called_once_with("Writing Data Files", total=2)
        assert progress.advance.call_count == 2


class TestAresDataInterfaceAbstractMethods:
    """Tests to verify abstract methods are properly defined."""

    def test_cannot_instantiate_abstract_class(self):
        with pytest.raises(TypeError):
            AresDataInterface()

    def test_concrete_implementation_works(self):
        instance = ConcreteDataInterface()
        assert hasattr(instance, "get")
        assert hasattr(instance, "add")
        assert hasattr(instance, "_save")


class TestAresDataInterfaceIntegration:
    """Integration tests for combined functionality."""

    def test_full_workflow_add_get(self):
        signals = [
            AresSignal(
                label="sig1",
                timestamps=np.array([0.0, 1.0, 2.0], dtype=np.float32),
                value=np.array([1.0, 2.0, 3.0], dtype=np.float32),
            ),
            AresSignal(
                label="sig2",
                timestamps=np.array([0.0, 1.0, 2.0], dtype=np.float32),
                value=np.array([4.0, 5.0, 6.0], dtype=np.float32),
            ),
        ]
        instance = ConcreteDataInterface(data=signals)
        result = instance.get()
        assert len(result) == 2
        assert result[0].label == "sig1"
        assert result[1].label == "sig2"

    def test_flyweight_caching(self):
        signal = AresSignal(
            label="test",
            timestamps=np.array([0.0, 1.0], dtype=np.float32),
            value=np.array([1, 2], dtype=np.int64),
        )
        instance1 = ConcreteDataInterface(data=[signal])
        instance2 = ConcreteDataInterface(data=[signal])
        assert instance1 is instance2
        assert instance1.hash == instance2.hash

    def test_get_with_label_filter(self):
        signals = [
            AresSignal(
                label="sig1",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([1.0, 2.0], dtype=np.float32),
            ),
            AresSignal(
                label="sig2",
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                value=np.array([3.0, 4.0], dtype=np.float32),
            ),
        ]
        instance = ConcreteDataInterface(data=signals)
        result = instance.get(label_filter=["sig1"])
        assert len(result) == 1
        assert result[0].label == "sig1"

    def test_get_withstepsize(self):
        signals = [
            AresSignal(
                label="sig1",
                timestamps=np.array([0.0, 0.5, 1.0, 1.5, 2.0], dtype=np.float32),
                value=np.array([0.0, 0.5, 1.0, 1.5, 2.0], dtype=np.float32),
            )
        ]
        instance = ConcreteDataInterface(data=signals)
        result = instance.get(stepsize=1000)
        assert result is not None
        assert len(result) == 1

    def test_origin_hash_combinations_ignore_unrelated_sources(self):
        """Test that merge combinations contain only hashes sharing an origin.

        The derived object shares the source hash with the first input, while
        the remaining inputs represent unrelated data sources and are omitted.
        """
        source = ConcreteDataInterface(
            data=[
                AresSignal(
                    label="source",
                    timestamps=np.array([0.0, 1.0], dtype=np.float32),
                    value=np.array([1.0, 2.0], dtype=np.float32),
                )
            ]
        )
        derived = ConcreteDataInterface(
            data=[
                AresSignal(
                    label="derived",
                    timestamps=np.array([0.0, 1.0], dtype=np.float32),
                    value=np.array([3.0, 4.0], dtype=np.float32),
                )
            ],
            dependencies=[source.hash],
        )
        unrelated = ConcreteDataInterface(
            data=[
                AresSignal(
                    label="unrelated",
                    timestamps=np.array([0.0, 1.0], dtype=np.float32),
                    value=np.array([5.0, 6.0], dtype=np.float32),
                )
            ]
        )

        combinations = get_common_source_hash_combinations(
            [
                [source.hash],
                [derived.hash],
                [unrelated.hash],
            ],
            AresDataInterface.cache,
        )

        assert combinations == [[source.hash, derived.hash]]


def test_select_by_source_priority_uses_pipeline_order():
    """Tests that the first source passed by the pipeline has highest priority."""
    signals = [
        AresSignal(
            label="vehicle_speed",
            source="secondary",
            timestamps=np.array([0.0]),
            value=np.array([10.0]),
        ),
        AresSignal(
            label="engine_speed",
            source="primary",
            timestamps=np.array([0.0]),
            value=np.array([20.0]),
        ),
        AresSignal(
            label="vehicle_speed",
            source="primary",
            timestamps=np.array([0.0]),
            value=np.array([30.0]),
        ),
    ]

    selected = AresDataInterface._select_by_source_priority(
        sim_data=signals,
        source_priority=["secondary", "primary"],
    )

    assert [(signal.label, signal.source) for signal in selected] == [
        ("vehicle_speed", "secondary"),
        ("engine_speed", "primary"),
    ]


def test_select_by_source_priority_warns_and_uses_first_unmatched_source(caplog):
    """Tests that unmatched duplicate labels warn and retain the first candidate."""
    signals = [
        AresSignal(
            label="vehicle_speed",
            source="unlisted_a",
            timestamps=np.array([0.0]),
            value=np.array([10.0]),
        ),
        AresSignal(
            label="vehicle_speed",
            source="unlisted_b",
            timestamps=np.array([0.0]),
            value=np.array([20.0]),
        ),
    ]

    with caplog.at_level(logging.WARNING):
        selected = AresDataInterface._select_by_source_priority(
            sim_data=signals,
            source_priority=["secondary", "primary"],
        )

    assert selected == [signals[0]]
    assert "vehicle_speed" in caplog.text
    assert "unlisted_a" in caplog.text
    assert "unlisted_b" in caplog.text
    assert "Using the first signal from source 'unlisted_a'" in caplog.text


def test_select_by_source_priority_keeps_unique_unmatched_signal():
    """Tests that a unique signal is retained even when its source is unlisted."""
    signal = AresSignal(
        label="vehicle_speed",
        source="unlisted",
        timestamps=np.array([0.0]),
        value=np.array([10.0]),
    )

    selected = AresDataInterface._select_by_source_priority(
        sim_data=[signal],
        source_priority=["secondary", "primary"],
    )

    assert selected == [signal]


def test_select_by_source_priority_falls_back_without_pipeline_sources(caplog):
    """Tests that duplicate labels fall back when the source priority is empty."""
    signals = [
        AresSignal(
            label="vehicle_speed",
            source="source_a",
            timestamps=np.array([0.0]),
            value=np.array([10.0]),
        ),
        AresSignal(
            label="vehicle_speed",
            source="source_b",
            timestamps=np.array([0.0]),
            value=np.array([20.0]),
        ),
    ]

    with caplog.at_level(logging.WARNING):
        selected = AresDataInterface._select_by_source_priority(signals, [])

    assert selected == [signals[0]]
    assert "source_a" in caplog.text
    assert "source_b" in caplog.text


# TEST: AresDataInterface._resample
def _make_signal_with_dropouts(dropped_samples: list[int]) -> AresSignal:
    """Create a 10 ms signal of 10 s length whose value is the true sample index.

    Args:
        dropped_samples (list[int]): Sample indices missing in the recording.

    Returns:
        AresSignal: Signal without the dropped samples.
    """
    sample_index = np.delete(np.arange(1001), dropped_samples)
    return AresSignal(
        label="recording",
        timestamps=sample_index * 0.01,
        value=sample_index.astype(np.float32),
    )


def test_resample_dropouts_within_tolerance_keep_samples():
    """Small dropouts within the tolerance must not alter the recorded samples."""
    signal = _make_signal_with_dropouts([200, 500, 700])

    result = AresDataInterface._resample([signal], stepsize=10, resample_tolerance=5)[0]

    assert np.array_equal(result.value[:998], signal.value)
    assert np.array_equal(result.value[998:], np.full(3, 1000, dtype=np.float32))
    assert np.allclose(result.timestamps, np.arange(1001) * 0.01)


@pytest.mark.parametrize("resample_tolerance", [None, 0, 5])
def test_resample_large_gap_keeps_event_time(resample_tolerance):
    """Events after a gap larger than the tolerance must keep their time.

    Args:
        resample_tolerance (int | None): Tolerated deviation in samples.
    """
    signal = _make_signal_with_dropouts(list(range(300, 500)))

    result = AresDataInterface._resample(
        [signal], stepsize=10, resample_tolerance=resample_tolerance
    )[0]

    event_idx = np.argmin(np.abs(result.value - 950))
    assert result.timestamps[event_idx] == pytest.approx(9.5, abs=1e-5)


def test_resample_rounding_errors_do_not_shift_samples():
    """Signals of one raster stay aligned if their time differs by rounding errors."""
    timestamps = 20_000 + np.arange(1001) * 0.01
    value = np.arange(1001, dtype=np.float32)
    signals = [
        AresSignal(label="early", timestamps=timestamps, value=value),
        AresSignal(label="late", timestamps=timestamps + 1e-9, value=value),
    ]

    result = AresDataInterface._resample(signals, stepsize=10, resample_tolerance=1)

    assert np.array_equal(result[0].value, value)
    assert np.array_equal(result[1].value, value)


@pytest.mark.parametrize("resample_method", ["linear", "cubic"])
@pytest.mark.parametrize(
    "start_time, end_time",
    [
        pytest.param(0.05, 0.95, id="between_samples"),
        pytest.param(0.12, 0.18, id="no_sample_in_overlap"),
    ],
)
def test_resample_interpolates_at_overlap_edges(
    resample_method, start_time, end_time, caplog
):
    """Samples outside the overlap must be used to interpolate at its edges.

    Args:
        resample_method (str): Resample method.
        start_time (float): Start of the overlap in seconds.
        end_time (float): End of the overlap in seconds.
        caplog (pytest.LogCaptureFixture): Enables the accuracy validation.
    """
    time_slow = np.arange(11) * 0.1
    time_fast = np.linspace(start_time, end_time, 7)
    signals = [
        AresSignal(label="slow", timestamps=time_slow, value=time_slow * 10),
        AresSignal(label="fast", timestamps=time_fast, value=time_fast),
    ]

    with caplog.at_level(logging.DEBUG, logger=data_interface_logger.name):
        result = AresDataInterface._resample(
            signals, stepsize=10, resample_method=resample_method
        )

    assert [signal.label for signal in result] == ["slow", "fast"]
    assert result[0].timestamps[0] == pytest.approx(start_time)
    assert result[0].timestamps[-1] == pytest.approx(end_time)
    assert np.allclose(result[0].value, result[0].timestamps * 10)


def test_resample_keeps_signal_with_nan_outside_overlap():
    """A NaN value outside the overlap must not remove a signal."""
    time_long = np.arange(301) * 0.01
    value_long = np.sin(time_long)
    value_long[250] = np.nan
    time_short = np.arange(101) * 0.01
    signals = [
        AresSignal(label="long", timestamps=time_long, value=value_long),
        AresSignal(label="short", timestamps=time_short, value=time_short),
    ]

    result = AresDataInterface._resample(signals, stepsize=10, resample_method="cubic")

    assert [signal.label for signal in result] == ["long", "short"]
    assert np.allclose(result[0].value, np.sin(time_short))


@pytest.mark.parametrize("resample_tolerance", [0, 5, 100])
def test_resample_interpolates_without_sample_in_overlap(resample_tolerance):
    """A signal without a sample in the overlap is resampled despite the tolerance.

    Args:
        resample_tolerance (int): Tolerated deviation in samples.
    """
    time_slow = np.arange(3.0)
    time_fast = 0.5 + np.arange(4) * 0.01
    signals = [
        AresSignal(label="slow", timestamps=time_slow, value=time_slow * 10),
        AresSignal(label="fast", timestamps=time_fast, value=time_fast),
    ]

    result = AresDataInterface._resample(
        signals, stepsize=10, resample_tolerance=resample_tolerance
    )

    assert [signal.label for signal in result] == ["slow", "fast"]
    assert np.allclose(result[0].timestamps, time_fast)
    assert np.allclose(result[0].value, time_fast * 10)


@pytest.mark.parametrize("dtype", [np.float64, np.int64])
@pytest.mark.parametrize("resample_tolerance", [None, 5])
def test_resample_removes_signals_without_samples(resample_tolerance, dtype, caplog):
    """A signal without any samples is removed with a warning.

    Args:
        resample_tolerance (int | None): Tolerated deviation in samples.
        dtype (type[np.number]): Data type of the signal values.
        caplog (pytest.LogCaptureFixture): Captured log output.
    """
    time = np.arange(4) * 0.01
    signals = [
        AresSignal(
            label="empty", timestamps=np.array([]), value=np.array([], dtype=dtype)
        ),
        AresSignal(label="valid", timestamps=time, value=time),
    ]

    with caplog.at_level(logging.WARNING):
        result = AresDataInterface._resample(
            signals, stepsize=10, resample_tolerance=resample_tolerance
        )

    assert [signal.label for signal in result] == ["valid"]
    assert "The signal could not be resampled." in caplog.text


# TEST: AresDataInterface._vstack with several time axes
def _make_stack_signal(label: str, time_offset: float, source: str) -> AresSignal:
    """Create a 10 ms signal whose inner timestamps are shifted.

    Args:
        label (str): Signal name.
        time_offset (float): Shift of all but the first and last timestamp in seconds.
        source (str): Signal source.

    Returns:
        AresSignal: Signal with the same start, end, and length for every offset.
    """
    timestamps = np.arange(10) * 0.01
    timestamps[1:-1] += time_offset
    return AresSignal(
        label=label, timestamps=timestamps, value=np.arange(10.0), source=source
    )


def test_vstack_warns_if_time_axes_split_stack(caplog):
    """Signals with different time axes are stacked separately with a warning.

    Args:
        caplog (pytest.LogCaptureFixture): Captured log output.
    """
    signals = [
        _make_stack_signal("x_0", 0.0, "a"),
        _make_stack_signal("x_1", 1e-4, "a"),
    ]

    with caplog.at_level(logging.WARNING):
        result = AresDataInterface._vstack(
            signals, [VStackPatternElement(pattern=r"(x)_\d")]
        )

    assert [signal.shape for signal in result[2:]] == [(10, 1), (10, 1)]
    assert "'x' (source 'a') is split into 2 stacks" in caplog.text
    assert "[['x_0'], ['x_1']]" in caplog.text


@pytest.mark.parametrize(
    "second_offset, second_source",
    [
        pytest.param(1e-4, "a", id="complete_stack_per_time_axis"),
        pytest.param(1e-4, "b", id="different_sources"),
    ],
)
def test_vstack_does_not_warn_for_complete_stacks(second_offset, second_source, caplog):
    """No warning is logged if every time axis or source has a complete stack.

    Args:
        second_offset (float): Time shift of the second pair of signals.
        second_source (str): Source of the second pair of signals.
        caplog (pytest.LogCaptureFixture): Captured log output.
    """
    signals = [
        _make_stack_signal(label, offset, source)
        for offset, source in [(0.0, "a"), (second_offset, second_source)]
        for label in ("x_0", "x_1")
    ]

    with caplog.at_level(logging.WARNING):
        result = AresDataInterface._vstack(
            signals, [VStackPatternElement(pattern=r"(x)_\d")]
        )

    assert [signal.shape for signal in result[4:]] == [(10, 2), (10, 2)]
    assert caplog.text == ""
