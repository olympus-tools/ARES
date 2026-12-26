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
import os
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from asammdf import MDF, Signal
from asammdf.blocks.utils import MdfException

from ares.interface.data.ares_signal import AresSignal
from ares.interface.data.mf4_handler import MF4Handler
from ares.pydantic_models.workflow_model import VStackPatternElement


def test_ares_mf4handler_file_init_read():
    """
    Test if mf4handler can be initialized with mf4-file mode "read".
    """
    mf4_filepath = Path(
        os.path.join(
            os.path.dirname(__file__),
            "../../../examples/data/data_example_1.mf4",
        )
    )

    if mf4_filepath.is_file():
        test_data = MF4Handler(
            file_path=mf4_filepath,
        )


def test_ares_mf4handler_file_init_write():
    """
    Test if mf4handler can be initialized with mf4-file mode "write".
    """
    mf4_filepath = Path(os.path.join(os.path.dirname(__file__), "test_file.mf4"))
    test_data_write01 = MF4Handler(file_path=None, signals=[])
    test_data_write01._save(mf4_filepath)

    if not mf4_filepath.is_file():
        assert "Argh. No mf-4-file was created. Check mf4_handler implementation."
    else:
        mf4_filepath.unlink()

    test_data_write02 = MF4Handler(file_path=None, signals=[])
    test_data_write02._save(mf4_filepath)

    if not mf4_filepath.is_file():
        assert "Argh. No mf-4-file was created. Check mf4_handler implementation."
    else:
        mf4_filepath.unlink()

    # WARN: The following part in the test leads to an recursion in asammdf. This is on purpose!
    with pytest.raises(MdfException):
        test_data_read = MF4Handler(file_path=mf4_filepath)


def test_ares_mf4handler_file_read_get():
    """
    Test if mf4handler can read signals from mf4-files.
    """
    mf4_filepath = Path(
        os.path.join(
            os.path.dirname(__file__),
            "../../../examples/data/data_example_1.mf4",
        )
    )

    if mf4_filepath.is_file():
        test_data = MF4Handler(
            file_path=mf4_filepath,
        )

    test_signal = test_data.get(["input_value"])
    test_signals = test_data.get([".*_"])

    assert test_signal is not None, "get() must return signals for existing label."
    assert len(test_signal) == 1, "Wrong number of signals were extracted."
    assert test_signal[0].label == "input_value", "The wrong signal was extracted."
    assert test_signals is not None, "get() must return signals for regex pattern."
    assert len(test_signals) != 1, (
        "Too few singals were extracted. Regex pattern should extract all available signals."
    )


def test_ares_mf4handler_file_write_get():
    """
    Test if mf4handler can read signals from created mf4-file.
    """
    mf4_filepath = Path(os.path.join(os.path.dirname(__file__), "test_file.mf4"))

    test_signal = AresSignal(
        label="test_signal",
        timestamps=np.array([1, 2, 3, 4], dtype=np.float32),
        value=np.array([1, 2, 3, 4], dtype=np.int64),
    )

    test_data_write = MF4Handler(file_path=None, data=[test_signal])
    test_signal_read = test_data_write.get()

    assert test_signal_read is not None, "get() must return signals after write init."
    assert len(test_signal_read) == 1, (
        "Wrong number of signals were extracted after write."
    )
    assert test_signal_read[0].label == "test_signal", (
        "The wrong signal label was written."
    )

    test_data_write._save(mf4_filepath)
    if not mf4_filepath.is_file():
        assert "Argh. No mf-4-file was created. Check mf4_handler implementation."
    else:
        mf4_filepath.unlink()


def test_ares_mf4handler_add_explicit():
    """
    Test if mf4handler.add() correctly adds signals when called explicitly after init.
    """
    signal_a = AresSignal(
        label="sig_a",
        timestamps=np.array([0.0, 1.0, 2.0], dtype=np.float32),
        value=np.array([10.0, 20.0, 30.0], dtype=np.float64),
        unit="m/s",
        description="velocity",
    )
    signal_b = AresSignal(
        label="sig_b",
        timestamps=np.array([0.0, 1.0, 2.0], dtype=np.float32),
        value=np.array([1, 2, 3], dtype=np.int32),
    )

    handler = MF4Handler(file_path=None)
    handler.add(data=[signal_a])
    handler.add(data=[signal_b])

    result = handler.get()

    assert result is not None, "get() must return signals after add()."
    labels = [s.label for s in result]
    assert "sig_a" in labels, "sig_a should be present after add()."
    assert "sig_b" in labels, "sig_b should be present after add()."
    assert len(result) == 2, "Exactly two signals should be present."


def test_ares_mf4handler_add_unequal_lengths_uses_separate_timebases():
    """Test that unequal signal lengths are written on separate timebases."""
    signal_a = AresSignal(
        label="sig_a",
        timestamps=np.array([0.0, 1.0, 2.0], dtype=np.float32),
        value=np.array([10.0, 20.0, 30.0], dtype=np.float64),
    )
    signal_b = AresSignal(
        label="sig_b",
        timestamps=np.array([0.0, 1.0], dtype=np.float32),
        value=np.array([1, 2], dtype=np.int32),
    )

    handler = MF4Handler(file_path=None)
    with patch.object(handler, "append") as append:
        handler.add(data=[signal_a, signal_b])

    assert append.call_count == 2
    assert all(call.kwargs["common_timebase"] is True for call in append.call_args_list)


def test_ares_mf4handler_add_2d_signal():
    """
    Test if mf4handler.add() correctly handles 2D signals (1D array per timestep).
    """
    timestamps = np.array([0.0, 1.0, 2.0, 3.0], dtype=np.float32)
    # shape (4 timesteps, 3 columns) -> ndim == 2
    value_2d = np.array(
        [[1, 2, 3], [4, 5, 6], [7, 8, 9], [10, 11, 12]], dtype=np.float32
    )

    signal_2d = AresSignal(
        label="sig_2d",
        timestamps=timestamps,
        value=value_2d,
    )

    handler = MF4Handler(file_path=None, data=[signal_2d])
    result = handler.get()

    assert result is not None, "get() must return signals after adding a 2D signal."
    assert len(result) == 1, "Exactly one signal should be present."
    assert result[0].label == "sig_2d", "Label must match the added 2D signal."


def test_ares_mf4handler_add_3d_signal():
    """
    Test if mf4handler.add() correctly handles 3D signals (2D array per timestep).
    """
    timestamps = np.array([0.0, 1.0, 2.0], dtype=np.float32)
    # shape (3 timesteps, 2 rows, 4 cols) -> ndim == 3
    value_3d = np.ones((3, 2, 4), dtype=np.float32)

    signal_3d = AresSignal(
        label="sig_3d",
        timestamps=timestamps,
        value=value_3d,
    )

    handler = MF4Handler(file_path=None, data=[signal_3d])
    result = handler.get()

    assert result is not None, "get() must return signals after adding a 3D signal."
    assert len(result) == 1, "Exactly one signal should be present."
    assert result[0].label == "sig_3d", "Label must match the added 3D signal."


def test_ares_mf4handler_add_4d_signal():
    """
    Test if mf4handler.add() handles arbitrary array dimensions greater than two.
    """
    timestamps = np.array([0.0, 1.0], dtype=np.float32)
    value_4d = np.ones((2, 2, 3, 4), dtype=np.float32)

    signal_4d = AresSignal(
        label="sig_4d",
        timestamps=timestamps,
        value=value_4d,
    )

    handler = MF4Handler(file_path=None, data=[signal_4d])
    result = handler.get()

    assert result is not None, "get() must return signals after adding a 4D signal."
    assert len(result) == 1, "Exactly one signal should be present."
    assert result[0].label == "sig_4d", "Label must match the added 4D signal."
    assert result[0].value.shape == value_4d.shape, "Array shape must be preserved."


def test_ares_mf4handler_add_keeps_duplicate_labels():
    """
    Test if mf4handler.add() keeps every signal sharing a label, so that
    duplicates from different sources can be resolved by the consumer.
    """
    signal_first = AresSignal(
        label="dup_signal",
        timestamps=np.array([0.0, 1.0], dtype=np.float32),
        value=np.array([1.0, 2.0], dtype=np.float32),
        source="source_a",
    )
    signal_last = AresSignal(
        label="dup_signal",
        timestamps=np.array([0.0, 1.0], dtype=np.float32),
        value=np.array([99.0, 100.0], dtype=np.float32),
        source="source_b",
    )

    handler = MF4Handler(file_path=None, data=[signal_first, signal_last])
    result = handler.get()

    assert result is not None, "get() must return signals."
    dup_signals = [s for s in result if s.label == "dup_signal"]
    assert len(dup_signals) == 2, "Every duplicate occurrence must be kept once."
    assert {s.source: s.value.tolist() for s in dup_signals} == {
        "source_a": [1.0, 2.0],
        "source_b": [99.0, 100.0],
    }


def test_ares_mf4handler_duplicate_labels_survive_save_and_load(tmp_path: Path):
    """Tests that scalar and array duplicates with different sources round-trip."""
    timestamps = np.array([0.0, 1.0], dtype=np.float32)
    signals = [
        AresSignal(
            label="scalar",
            timestamps=timestamps,
            value=np.array([1.0, 2.0], dtype=np.float32),
            source="source_a",
        ),
        AresSignal(
            label="array",
            timestamps=timestamps,
            value=np.zeros((2, 2, 3), dtype=np.float32),
            source="source_a",
        ),
        AresSignal(
            label="scalar",
            timestamps=timestamps,
            value=np.array([3.0, 4.0], dtype=np.float32),
            source="source_b",
        ),
        AresSignal(
            label="array",
            timestamps=timestamps,
            value=np.ones((2, 2, 3), dtype=np.float32),
            source="source_b",
        ),
    ]
    file_path = tmp_path / "duplicates.mf4"

    MF4Handler(file_path=None, data=signals)._save(output_path=file_path)
    handler = MF4Handler(file_path=file_path)
    result = handler.get(label_filter=["^scalar$", "^array$"])
    handler.close()

    assert result is not None
    by_key = {(s.label, s.source): s.value for s in result}
    assert len(result) == 4
    assert by_key[("scalar", "source_a")].tolist() == [1.0, 2.0]
    assert by_key[("scalar", "source_b")].tolist() == [3.0, 4.0]
    assert np.array_equal(by_key[("array", "source_a")], np.zeros((2, 2, 3)))
    assert np.array_equal(by_key[("array", "source_b")], np.ones((2, 2, 3)))


def test_ares_mf4handler_vstack_separates_sources_and_timebases():
    """Tests that vstack does not combine arrays across sources or timebases."""

    timestamps = np.array([0.0, 1.0], dtype=np.float32)
    other_timestamps = np.array([0.0, 1.0, 2.0], dtype=np.float32)
    signals = [
        AresSignal(
            label=f"array_{index}",
            timestamps=signal_timestamps,
            value=np.array(values, dtype=np.float32),
            source=source,
        )
        for source, signal_timestamps, arrays in [
            ("source_a", timestamps, [[1.0, 2.0], [3.0, 4.0]]),
            ("source_b", timestamps, [[10.0, 20.0], [30.0, 40.0]]),
            (
                "source_a",
                other_timestamps,
                [[100.0, 200.0, 300.0], [400.0, 500.0, 600.0]],
            ),
        ]
        for index, values in enumerate(arrays)
    ]
    handler = MF4Handler(file_path=None, data=signals)

    result = handler.get(
        vstack_pattern=[
            VStackPatternElement(pattern=r"(array)_([0-9]+)", signal_name=1, axes=[2])
        ]
    )

    assert result is not None
    stacked = {
        (signal.source, tuple(signal.timestamps.tolist())): signal
        for signal in result
        if signal.label == "array"
    }
    assert set(stacked) == {
        ("source_a", (0.0, 1.0)),
        ("source_b", (0.0, 1.0)),
        ("source_a", (0.0, 1.0, 2.0)),
    }
    assert np.array_equal(
        stacked[("source_a", (0.0, 1.0))].value,
        np.array([[1.0, 3.0], [2.0, 4.0]], dtype=np.float32),
    )
    assert np.array_equal(
        stacked[("source_b", (0.0, 1.0))].value,
        np.array([[10.0, 30.0], [20.0, 40.0]], dtype=np.float32),
    )
    assert np.array_equal(
        stacked[("source_a", (0.0, 1.0, 2.0))].value,
        np.array([[100.0, 400.0], [200.0, 500.0], [300.0, 600.0]], dtype=np.float32),
    )


def test_ares_mf4handler_get_reads_single_and_duplicate_channels(tmp_path: Path):
    """Tests that a filter returns single channels and every duplicate occurrence."""
    file_path = tmp_path / "duplicate_channels.mf4"
    mdf = MDF(version="4.10")
    mdf.append(
        [
            Signal(
                samples=np.array([7.0, 8.0], dtype=np.float32),
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                name="single_signal",
            ),
            Signal(
                samples=np.array([1.0, 2.0], dtype=np.float32),
                timestamps=np.array([0.0, 1.0], dtype=np.float32),
                name="dup_signal",
            ),
        ]
    )
    mdf.append(
        [
            Signal(
                samples=np.array([99.0, 100.0, 101.0], dtype=np.float32),
                timestamps=np.array([0.0, 1.0, 2.0], dtype=np.float32),
                name="dup_signal",
            )
        ]
    )
    mdf.save(file_path)
    mdf.close()

    handler = MF4Handler(file_path=file_path)
    result = handler.get(label_filter=["single_signal", "dup_signal"])
    handler.close()

    assert result is not None
    assert len(result) == 3
    single_signal = next(signal for signal in result if signal.label == "single_signal")
    duplicate_signals = [
        signal.value.tolist() for signal in result if signal.label == "dup_signal"
    ]
    assert single_signal.value.tolist() == [7.0, 8.0]
    assert duplicate_signals == [[1.0, 2.0], [99.0, 100.0, 101.0]]


def test_ares_mf4handler_get_no_match_returns_none():
    """
    Test if mf4handler.get() returns None when the label filter matches nothing.
    """
    signal = AresSignal(
        label="real_signal",
        timestamps=np.array([0.0, 1.0, 2.0], dtype=np.float32),
        value=np.array([1.0, 2.0, 3.0], dtype=np.float32),
    )

    handler = MF4Handler(file_path=None, data=[signal])
    result = handler.get(label_filter=["nonexistent_signal_xyz"])

    assert result is None, "get() must return None when no signals match the filter."


def test_ares_mf4handler_get_with_stepsize():
    """
    Test if mf4handler.get() correctly resamples signals when stepsize is provided.
    """
    mf4_filepath = Path(
        os.path.join(
            os.path.dirname(__file__),
            "../../../examples/data/data_example_1.mf4",
        )
    )

    if not mf4_filepath.is_file():
        pytest.skip("Example mf4 file not available.")

    handler = MF4Handler(file_path=mf4_filepath)
    result_raw = handler.get()
    result_resampled = handler.get(stepsize=10)

    assert result_raw is not None, "get() without stepsize must return signals."
    assert result_resampled is not None, "get() with stepsize must return signals."
    assert len(result_resampled) == len(result_raw), (
        "Number of signals must not change after resampling."
    )
    # All resampled signals must share the same timestamps
    ref_timestamps = result_resampled[0].timestamps
    for sig in result_resampled[1:]:
        assert np.array_equal(sig.timestamps, ref_timestamps), (
            "All resampled signals must share a common time vector."
        )


def test_ares_mf4handler_get_resolves_source_priority_before_resampling():
    """
    Test if mf4handler.get() applies the source priority before resampling, so that a
    discarded short duplicate does not truncate the preferred signal.
    """
    short_timestamps = np.arange(0.0, 1.05, 0.1, dtype=np.float32)
    long_timestamps = np.arange(0.0, 10.05, 0.1, dtype=np.float32)
    signals = [
        AresSignal(
            label="speed",
            timestamps=short_timestamps,
            value=np.ones_like(short_timestamps),
            source="secondary",
        ),
        AresSignal(
            label="speed",
            timestamps=long_timestamps,
            value=np.ones_like(long_timestamps),
            source="primary",
        ),
    ]

    handler = MF4Handler(file_path=None, data=signals)
    result = handler.get(stepsize=100, source_priority=["primary", "secondary"])

    assert result is not None, "get() with source_priority must return signals."
    assert [s.source for s in result] == ["primary"], "Only the preferred source stays."
    assert result[0].timestamps[-1] == np.float32(10.0), (
        "The preferred signal must not be cut to the overlap with discarded duplicates."
    )


def test_ares_mf4handler_get_sources_reads_metadata_without_decoding_samples():
    """
    Test if mf4handler.get_sources() returns the same sources as get() while
    respecting the label filter and without decoding any signal samples.
    """
    timestamps = np.array([0.0, 1.0], dtype=np.float32)
    signals = [
        AresSignal(label="a", timestamps=timestamps, value=timestamps, source="s1"),
        AresSignal(label="a", timestamps=timestamps, value=timestamps, source="s2"),
        AresSignal(label="b", timestamps=timestamps, value=timestamps, source="s3"),
    ]

    handler = MF4Handler(file_path=None, data=signals, label_filter=["^a$"])
    expected = {signal.source for signal in handler.get()}

    with patch.object(MF4Handler, "_get_signals", side_effect=AssertionError):
        sources = handler.get_sources()

    assert sources == expected == {"s1", "s2"}


def test_ares_mf4handler_get_with_vstack_pattern():
    """
    Test if mf4handler.get() correctly applies vstack_pattern to stack 1D signals to 2D.
    """

    timestamps = np.array([0.0, 1.0, 2.0, 3.0], dtype=np.float32)
    signals = [
        AresSignal(
            label=f"channel_{i}",
            timestamps=timestamps,
            value=np.array([float(i)] * 4, dtype=np.float64),
        )
        for i in range(3)
    ]

    handler = MF4Handler(file_path=None, data=signals)

    vstack = VStackPatternElement(pattern=r"(channel)_(\d+)", signal_name=1, axes=[2])
    result = handler.get(vstack_pattern=[vstack])

    assert result is not None, "get() with vstack_pattern must return signals."
    stacked = [s for s in result if s.label == "channel"]
    assert len(stacked) == 1, "Exactly one stacked signal 'channel' should be produced."
    assert stacked[0].ndim == 2, "Stacked signal must be 2D."


def test_ares_mf4handler_init_with_label_filter():
    """
    Test if mf4handler initialized with label_filter only returns filtered signals on get().
    """
    mf4_filepath = Path(
        os.path.join(
            os.path.dirname(__file__),
            "../../../examples/data/data_example_1.mf4",
        )
    )

    if not mf4_filepath.is_file():
        pytest.skip("Example mf4 file not available.")

    handler = MF4Handler(file_path=mf4_filepath, label_filter=["input_value"])
    result = handler.get()

    assert result is not None, "get() must return signals when label_filter matches."
    assert len(result) == 1, (
        "Only one signal should be returned with exact label_filter."
    )
    assert result[0].label == "input_value", "The filtered signal label must match."


# ---------------------------------------------------------------------------
# DTYPE_MAP tests
# ---------------------------------------------------------------------------

# All dtypes present in MF4Handler.DTYPE_MAP
_DTYPE_MAP_DTYPES = [
    np.float32,
    np.float64,
    np.bool_,
    np.int8,
    np.int16,
    np.int32,
    np.int64,
    np.uint8,
    np.uint16,
    np.uint32,
    np.uint64,
]


@pytest.mark.parametrize("dtype", _DTYPE_MAP_DTYPES)
def test_ares_mf4handler_dtype_map_2d_roundtrip(dtype):
    """
    Test that every dtype in DTYPE_MAP survives an add() -> get() round-trip
    for a 2D signal (1D array per timestep).
    Each mapped dtype must be accepted by add() without raising and the signal
    must be retrievable by get() with its label intact.
    """
    timestamps = np.array([0.0, 1.0, 2.0, 3.0], dtype=np.float32)
    value_2d = np.array([[1, 2], [3, 4], [5, 6], [7, 8]], dtype=dtype)

    signal = AresSignal(
        label=f"sig_2d_{np.dtype(dtype).name}",
        timestamps=timestamps,
        value=value_2d,
    )

    assert np.dtype(dtype) in MF4Handler.DTYPE_MAP, (
        f"dtype {dtype} must be present in MF4Handler.DTYPE_MAP."
    )

    handler = MF4Handler(file_path=None, data=[signal])
    result = handler.get()

    assert result is not None, (
        f"get() must return signals for 2D signal with dtype {dtype}."
    )
    assert len(result) == 1, f"Exactly one signal expected for dtype {dtype}."
    assert result[0].label == signal.label, (
        f"Signal label must be preserved for dtype {dtype}."
    )


@pytest.mark.parametrize("dtype", _DTYPE_MAP_DTYPES)
def test_ares_mf4handler_dtype_map_3d_roundtrip(dtype):
    """
    Test that every dtype in DTYPE_MAP survives an add() -> get() round-trip
    for a 3D signal (2D array per timestep).
    Each mapped dtype must be accepted by add() without raising and the signal
    must be retrievable by get() with its label intact.
    """
    timestamps = np.array([0.0, 1.0, 2.0], dtype=np.float32)
    value_3d = np.ones((3, 2, 3), dtype=dtype)

    signal = AresSignal(
        label=f"sig_3d_{np.dtype(dtype).name}",
        timestamps=timestamps,
        value=value_3d,
    )

    assert np.dtype(dtype) in MF4Handler.DTYPE_MAP, (
        f"dtype {dtype} must be present in MF4Handler.DTYPE_MAP."
    )

    handler = MF4Handler(file_path=None, data=[signal])
    result = handler.get()

    assert result is not None, (
        f"get() must return signals for 3D signal with dtype {dtype}."
    )
    assert len(result) == 1, f"Exactly one signal expected for dtype {dtype}."
    assert result[0].label == signal.label, (
        f"Signal label must be preserved for dtype {dtype}."
    )


def test_ares_mf4handler_dtype_map_coverage():
    """
    Test that MF4Handler.DTYPE_MAP contains exactly the expected set of dtypes.
    Catches accidental additions or removals from the map.
    """
    expected_dtypes = {
        np.dtype(np.float32),
        np.dtype(np.float64),
        np.dtype(np.bool_),
        np.dtype(np.int8),
        np.dtype(np.int16),
        np.dtype(np.int32),
        np.dtype(np.int64),
        np.dtype(np.uint8),
        np.dtype(np.uint16),
        np.dtype(np.uint32),
        np.dtype(np.uint64),
    }

    assert set(MF4Handler.DTYPE_MAP.keys()) == expected_dtypes, (
        "MF4Handler.DTYPE_MAP does not match the expected set of dtypes. "
        "Update DTYPE_MAP or this test to keep them in sync."
    )


def test_ares_mf4handler_dtype_map_unmapped_dtype_raises():
    """
    Test that add() raises a KeyError when a 2D signal carries a dtype
    that is not present in DTYPE_MAP (e.g. complex128).
    This documents the current, intentional behaviour: unsupported dtypes
    must be converted by the caller before passing to MF4Handler.
    """
    timestamps = np.array([0.0, 1.0, 2.0], dtype=np.float32)
    # complex128 is not in DTYPE_MAP
    value_unmapped = np.array(
        [[1 + 2j, 3 + 4j], [5 + 6j, 7 + 8j], [9 + 10j, 11 + 12j]], dtype=np.complex128
    )

    signal = AresSignal(
        label="sig_unmapped_dtype",
        timestamps=timestamps,
        value=value_unmapped,
    )

    assert np.dtype(np.complex128) not in MF4Handler.DTYPE_MAP, (
        "complex128 must not be in DTYPE_MAP for this test to be valid."
    )

    handler = MF4Handler(file_path=None)
    with pytest.raises(KeyError):
        handler.add(data=[signal])


# TEST: timestamps of recordings with gaps
def test_ares_mf4handler_gap_survives_save_and_load(tmp_path: Path):
    """Reading and writing a recording with a gap keeps all timestamps.

    Args:
        tmp_path (Path): Temporary directory for the mf4 files.
    """
    timestamps = np.delete(np.arange(1001), np.arange(300, 500)) * np.float32(0.01)
    signal = AresSignal(
        label="gap", timestamps=timestamps, value=np.arange(len(timestamps))
    )
    first_path = tmp_path / "first.mf4"
    second_path = tmp_path / "second.mf4"

    MF4Handler(file_path=None, data=[signal])._save(first_path)
    first_read = MF4Handler(file_path=first_path).get(["gap"])
    MF4Handler(file_path=None, data=first_read)._save(second_path)
    second_read = MF4Handler(file_path=second_path).get(["gap"])

    assert np.array_equal(second_read[0].timestamps, signal.timestamps)
    assert np.array_equal(second_read[0].value, signal.value)


# TEST: stacking of resampled signals
def _make_raster_signal(label: str, offset: float, stepsize: float) -> AresSignal:
    """Create a 1 s signal whose value is its time plus an offset.

    Args:
        label (str): Signal name.
        offset (float): Offset of the values, identifies the signal.
        stepsize (float): Raster of the signal in seconds.

    Returns:
        AresSignal: Signal of source "ecu".
    """
    timestamps = np.arange(round(1 / stepsize) + 1) * stepsize
    return AresSignal(
        label=label, timestamps=timestamps, value=timestamps + offset, source="ecu"
    )


@pytest.mark.parametrize("source_priority", [None, ["ecu"]])
@pytest.mark.parametrize("pattern", [r"(x)_\d", r"(x)_(\d)"])
def test_ares_mf4handler_get_stacks_resampled_signals(pattern, source_priority, caplog):
    """Different timestamps do not split a stack if the signals are resampled.

    Args:
        pattern (str): Stack pattern without and with a stacking axis.
        source_priority (list[str] | None): Source names by priority.
        caplog (pytest.LogCaptureFixture): Captured log output.
    """
    jitter = _make_raster_signal("x_1", offset=2.0, stepsize=0.01)
    jitter.timestamps[1:-1] += 1e-4
    jitter.value = jitter.timestamps + 2.0
    signals = [
        _make_raster_signal("x_0", offset=1.0, stepsize=0.01),
        jitter,
        _make_raster_signal("x_2", offset=3.0, stepsize=0.02),
    ]
    handler = MF4Handler(file_path=None, data=signals)

    with caplog.at_level(logging.WARNING):
        result = handler.get(
            stepsize=10,
            vstack_pattern=[VStackPatternElement(pattern=pattern)],
            source_priority=source_priority,
        )

    stacks = [signal for signal in result if signal.label == "x"]
    assert len(stacks) == 1
    expected = stacks[0].timestamps[:, np.newaxis] + np.array([1.0, 2.0, 3.0])
    assert np.allclose(np.sort(stacks[0].value, axis=1), expected, atol=1e-6)
    assert "is split into" not in caplog.text


@pytest.mark.parametrize("pattern", [r"(x)_\d", r"(x)_(\d)"])
def test_ares_mf4handler_get_keeps_stacks_of_rasters_apart(pattern, caplog):
    """Signals recorded in two rasters result in one complete stack per raster.

    Args:
        pattern (str): Stack pattern without and with a stacking axis.
        caplog (pytest.LogCaptureFixture): Captured log output.
    """
    signals = [
        _make_raster_signal(label, offset=offset, stepsize=stepsize)
        for stepsize, offset in [(0.01, 1.0), (0.02, 5.0)]
        for label in ("x_0", "x_1")
    ]
    handler = MF4Handler(file_path=None, data=signals)

    with caplog.at_level(logging.WARNING):
        result = handler.get(
            stepsize=10, vstack_pattern=[VStackPatternElement(pattern=pattern)]
        )

    stacks = [signal for signal in result if signal.label == "x"]
    assert [stack.shape for stack in stacks] == [(101, 2), (101, 2)]
    assert np.allclose(stacks[0].value[0], 1.0)
    assert np.allclose(stacks[1].value[0], 5.0)
    assert caplog.text == ""
