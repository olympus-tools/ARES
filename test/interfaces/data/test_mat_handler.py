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
from unittest.mock import patch

import h5py
import numpy as np
import pytest
from mati.mati import MatInterface

from ares.interface.data import AresDataInterface
from ares.interface.data.ares_signal import AresSignal
from ares.interface.data.mat_handler import MATHandler
from ares.pydantic_models.workflow_model import VStackPatternElement


def _make_scalar_signal(
    label: str = "test_signal",
    n: int = 4,
    dtype: type = np.float64,
    source: str | None = None,
) -> AresSignal:
    """Return a simple 1-D scalar AresSignal.

    Args:
        label (str): Signal label.
        n (int): Number of samples.
        dtype (type): Numpy dtype of the signal values.
        source (str | None): Optional signal source.

    Returns:
        AresSignal: Signal with linearly spaced timestamps and values.
    """
    return AresSignal(
        label=label,
        timestamps=np.linspace(0.0, 1.0, n, dtype=np.float64),
        value=np.array([1, 2, 3, 4], dtype=dtype)[:n],
        source=source,
    )


def _write_mat(
    file_path: Path,
    signals: list[AresSignal],
    **kwargs,
):
    """Write signals to a MAT file through MATHandler.

    Args:
        file_path (Path): Output file path.
        signals (list[AresSignal]): Signals to write.
        **kwargs: Additional arguments passed to MATHandler._save().
    """
    MATHandler(file_path=None, data=signals)._save(file_path, **kwargs)


# TEST: initialization
def test_mat_handler_init_write_mode():
    """MATHandler can be initialised without a file path (write mode)."""
    handler = MATHandler(file_path=None)
    assert handler.data == []
    assert handler.file_path is None


def test_mat_handler_init_write_mode_with_signals():
    """MATHandler can be initialised with signals in write mode."""
    signal = _make_scalar_signal()
    handler = MATHandler(file_path=None, data=[signal])
    assert handler.data == [signal]


def test_mat_handler_init_read_mode_existing_file(tmp_path: Path):
    """MATHandler loads an existing .mat file during initialization.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "init.mat"
    _write_mat(file_path, [_make_scalar_signal()])

    handler = MATHandler(file_path=file_path)

    assert handler.file_path == str(file_path)
    assert [signal.label for signal in handler.data] == ["test_signal"]
    assert handler._available_signals == {"test_signal"}


def test_mat_handler_create_uses_registered_handler(tmp_path: Path):
    """AresDataInterface.create selects MATHandler for .mat files.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "registered.mat"
    _write_mat(file_path, [_make_scalar_signal()])

    handler = AresDataInterface.create(file_path=file_path)

    assert isinstance(handler, MATHandler)
    assert AresDataInterface._handlers[".mat"] is MATHandler


# TEST: saving
def test_mat_handler_save_creates_file(tmp_path: Path):
    """_save() creates a .mat file on disk.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "save.mat"
    signal = _make_scalar_signal()

    MATHandler(file_path=None, data=[signal])._save(file_path)

    assert file_path.is_file()


def test_mat_handler_save_produces_valid_hdf5(tmp_path: Path):
    """The written .mat file is a valid HDF5 file.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "valid.mat"
    _write_mat(file_path, [_make_scalar_signal()])

    with h5py.File(file_path, "r") as file:
        assert len(file.keys()) > 0


def test_mat_handler_save_has_mat_signature(tmp_path: Path):
    """The first 128 bytes of the written file contain the MATLAB 7.3 signature.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "signature.mat"
    _write_mat(file_path, [_make_scalar_signal()])

    with open(file_path, "rb") as file:
        header = file.read(128)

    assert header[:6] == b"MATLAB"
    assert header[126:128] == b"IM"
    version = int.from_bytes(header[124:126], "little")
    assert version == 0x0200


def test_mat_handler_save_multiple_signals(tmp_path: Path):
    """Multiple signals can be written to the same .mat file.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "multiple.mat"
    signals = [
        _make_scalar_signal("sig_a", dtype=np.float64),
        _make_scalar_signal("sig_b", dtype=np.float32),
        _make_scalar_signal("sig_c", dtype=np.int32),
    ]

    _write_mat(file_path, signals)

    with h5py.File(file_path, "r") as file:
        keys = list(file.keys())
    assert "sig_a" in keys
    assert "sig_b" in keys
    assert "sig_c" in keys


def test_mat_handler_save_supports_format_kwarg(tmp_path: Path):
    """_save() forwards format kwargs to MatInterface.write().

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "legacy_v7.mat"
    signal = _make_scalar_signal("legacy_signal")
    _write_mat(file_path, [signal], format="v7")

    reader = MATHandler(file_path=file_path)
    result = reader.get()

    assert result is not None
    assert [item.label for item in result] == ["legacy_signal"]
    np.testing.assert_allclose(result[0].value, signal.value)


def test_mat_handler_save_rejects_duplicate_labels(tmp_path: Path, caplog):
    """MAT files cannot store duplicate top-level labels and reject them with an error.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
        caplog: Pytest log capture fixture.
    """
    file_path = tmp_path / "duplicates.mat"
    signals = [
        _make_scalar_signal("duplicate", source="source_a"),
        _make_scalar_signal("duplicate", source="source_b"),
    ]
    handler = MATHandler(file_path=None, data=signals)

    with pytest.raises(ValueError, match="duplicate signal labels"):
        # @safely_run intentionally swallows exceptions at the boundary.
        handler._save.__wrapped__(handler, file_path)

    handler._save(file_path)

    assert not file_path.exists()
    assert "duplicate signal labels" in caplog.text


def test_mat_handler_save_group_contains_time_data_events(tmp_path: Path):
    """Each signal group contains 'Time', 'Data', and an 'Events' group.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "structure.mat"
    _write_mat(file_path, [_make_scalar_signal("my_sig")])

    with h5py.File(file_path, "r") as file:
        group = file["my_sig"]
        group_keys = set(group.keys())
        events_is_group = isinstance(group["Events"], h5py.Group)
        attributes = dict(group["Data"].attrs)
        group_class = group.attrs["MATLAB_class"]

    assert {"Time", "Data", "Events"} <= group_keys
    assert events_is_group
    assert group_class == b"timeseries"
    assert "MATLAB_class" in attributes


@pytest.mark.parametrize(
    "dtype, expected_class",
    [
        (np.float64, b"double"),
        (np.float32, b"single"),
        (np.int8, b"int8"),
        (np.uint8, b"uint8"),
        (np.int16, b"int16"),
        (np.uint16, b"uint16"),
        (np.int32, b"int32"),
        (np.uint32, b"uint32"),
        (np.int64, b"int64"),
        (np.uint64, b"uint64"),
        (np.bool_, b"logical"),
    ],
)
def test_mat_handler_write_preserves_matlab_class(
    tmp_path: Path,
    dtype: type,
    expected_class: bytes,
):
    """Written signals map numpy dtypes to the expected MATLAB classes.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
        dtype (type): Numpy dtype under test.
        expected_class (bytes): Expected MATLAB class attribute value.
    """
    file_path = tmp_path / f"dtype_{np.dtype(dtype).name}.mat"
    _write_mat(file_path, [_make_scalar_signal("sig", dtype=dtype)])

    with h5py.File(file_path, "r") as file:
        matlab_class = file["sig"]["Data"].attrs["MATLAB_class"]

    assert matlab_class.rstrip(b"\x00") == expected_class


# TEST: round trips
def test_mat_handler_round_trip_scalar_float64(tmp_path: Path):
    """Write a float64 signal and read back values and timestamps unchanged.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "round_trip_f64.mat"
    timestamps = np.array([0.0, 0.1, 0.2, 0.3], dtype=np.float64)
    values = np.array([10.0, 20.0, 30.0, 40.0], dtype=np.float64)
    signal = AresSignal(label="sig_f64", timestamps=timestamps, value=values)
    _write_mat(file_path, [signal])

    result = MATHandler(file_path=file_path).get()

    assert result is not None
    assert len(result) == 1
    assert result[0].label == "sig_f64"
    np.testing.assert_array_equal(result[0].value, values)
    np.testing.assert_array_almost_equal(result[0].timestamps, timestamps)


def test_mat_handler_round_trip_scalar_int32(tmp_path: Path):
    """Write an int32 signal and read back values unchanged.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "round_trip_i32.mat"
    timestamps = np.array([0.0, 1.0, 2.0], dtype=np.float64)
    values = np.array([-1, 0, 1], dtype=np.int32)
    signal = AresSignal(label="sig_i32", timestamps=timestamps, value=values)
    _write_mat(file_path, [signal])

    result = MATHandler(file_path=file_path).get()

    assert result is not None
    assert len(result) == 1
    np.testing.assert_array_equal(result[0].value, values)


def test_mat_handler_round_trip_2d_signal(tmp_path: Path):
    """Write a 2-D array signal and read it back unchanged.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "round_trip_2d.mat"
    timestamps = np.arange(5, dtype=np.float64)
    values = np.arange(15, dtype=np.float64).reshape(5, 3)
    signal = AresSignal(label="sig_2d", timestamps=timestamps, value=values)
    _write_mat(file_path, [signal])

    result = MATHandler(file_path=file_path).get()

    assert result is not None
    assert len(result) == 1
    np.testing.assert_array_equal(result[0].value, values)


def test_mat_handler_round_trip_3d_signal(tmp_path: Path):
    """Write a 3-D array signal and read it back unchanged.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "round_trip_3d.mat"
    timestamps = np.arange(4, dtype=np.float64)
    values = np.arange(24, dtype=np.float64).reshape(4, 3, 2)
    signal = AresSignal(label="sig_3d", timestamps=timestamps, value=values)
    _write_mat(file_path, [signal])

    result = MATHandler(file_path=file_path).get()

    assert result is not None
    assert len(result) == 1
    np.testing.assert_array_equal(result[0].value, values)


# TEST: get label filtering
def test_mat_handler_get_with_explicit_filter(tmp_path: Path):
    """get() with label_filter only returns matching signals.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "filter.mat"
    signals = [
        _make_scalar_signal("sig_1"),
        _make_scalar_signal("sig_2"),
        _make_scalar_signal("other"),
    ]
    _write_mat(file_path, signals)

    filtered = MATHandler(file_path=file_path).get(label_filter=["sig_1", "sig_2"])

    assert filtered is not None
    assert {signal.label for signal in filtered} == {"sig_1", "sig_2"}


def test_mat_handler_get_with_regex_filter(tmp_path: Path):
    """get() resolves regex patterns in label_filter like MF4Handler.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "regex_filter.mat"
    signals = [
        _make_scalar_signal("sig_1"),
        _make_scalar_signal("sig_2"),
        _make_scalar_signal("other"),
    ]
    _write_mat(file_path, signals)

    filtered = MATHandler(file_path=file_path).get(label_filter=["^sig_"])

    assert filtered is not None
    assert {signal.label for signal in filtered} == {"sig_1", "sig_2"}


def test_mat_handler_get_no_signals(tmp_path: Path):
    """get() returns None when the label filter matches nothing.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "no_signals.mat"
    _write_mat(file_path, [_make_scalar_signal("unique_signal")])

    result = MATHandler(file_path=file_path).get(label_filter=["non_existent_signal"])

    assert result is None


def test_mat_handler_init_with_label_filter(tmp_path: Path):
    """A handler label_filter is applied when get() receives no explicit filter.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "init_filter.mat"
    signals = [
        _make_scalar_signal("sig_1"),
        _make_scalar_signal("sig_2"),
    ]
    _write_mat(file_path, signals)

    handler = MATHandler(file_path=file_path, label_filter=["sig_1"])

    result = handler.get()

    assert result is not None
    assert [signal.label for signal in result] == ["sig_1"]


def test_mat_handler_explicit_label_filter_overrides_init_filter(tmp_path: Path):
    """An explicit get() label_filter replaces the filter set at initialization.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "override_filter.mat"
    signals = [
        _make_scalar_signal("sig_1"),
        _make_scalar_signal("sig_2"),
    ]
    _write_mat(file_path, signals)

    handler = MATHandler(file_path=file_path, label_filter=["sig_1"])
    result = handler.get(label_filter=["sig_2"])

    assert result is not None
    assert [signal.label for signal in result] == ["sig_2"]


# TEST: get resampling, stacking and source priority
def test_mat_handler_get_resampling_low(tmp_path: Path):
    """get() resamples signals to a coarser time vector when stepsize is given.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "resample_low.mat"
    timestamps = np.linspace(0.0, 10.0, 101, dtype=np.float64)
    signal = AresSignal(
        label="resample_sig",
        timestamps=timestamps,
        value=np.sin(timestamps),
    )
    _write_mat(file_path, [signal])

    resampled_signals = MATHandler(file_path=file_path).get(stepsize=200)

    assert resampled_signals is not None
    assert len(resampled_signals) == 1
    assert resampled_signals[0].label == "resample_sig"
    np.testing.assert_allclose(
        resampled_signals[0].timestamps[1] - resampled_signals[0].timestamps[0],
        0.2,
    )
    assert len(resampled_signals[0].value) == len(resampled_signals[0].timestamps)


def test_mat_handler_get_resampling_high(tmp_path: Path):
    """get() resamples signals to a finer time vector when stepsize is given.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "resample_high.mat"
    timestamps = np.linspace(0.0, 10.0, 101, dtype=np.float64)
    signal = AresSignal(
        label="resample_sig",
        timestamps=timestamps,
        value=np.sin(timestamps),
    )
    _write_mat(file_path, [signal])

    resampled_signals = MATHandler(file_path=file_path).get(stepsize=50)

    assert resampled_signals is not None
    assert len(resampled_signals) == 1
    assert resampled_signals[0].label == "resample_sig"
    np.testing.assert_allclose(
        resampled_signals[0].timestamps[1] - resampled_signals[0].timestamps[0],
        0.05,
    )
    assert len(resampled_signals[0].value) == len(resampled_signals[0].timestamps)


def test_mat_handler_get_forwards_resample_method_and_tolerance(tmp_path: Path):
    """get() forwards resample_method and resample_tolerance to resampling.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "resample_options.mat"
    timestamps = np.linspace(0.0, 10.0, 101, dtype=np.float64)
    signal = AresSignal(
        label="resample_sig",
        timestamps=timestamps,
        value=np.sin(timestamps),
    )
    _write_mat(file_path, [signal])
    handler = MATHandler(file_path=file_path)

    cubic = handler.get(stepsize=200, resample_method="cubic")
    within_tolerance = handler.get(stepsize=100, resample_tolerance=1)

    assert cubic is not None
    assert within_tolerance is not None
    assert len(cubic[0].timestamps) == 51
    np.testing.assert_allclose(
        within_tolerance[0].timestamps,
        np.linspace(0.0, 10.0, 101, dtype=np.float32),
        atol=1e-4,
    )


def test_mat_handler_get_with_vstack_pattern():
    """get() applies vstack_pattern to stack matching signals into arrays."""
    timestamps = np.linspace(0.0, 1.0, 4, dtype=np.float32)
    signals = [
        AresSignal(
            label=f"channel_{index}",
            timestamps=timestamps,
            value=np.array([float(index)] * 4, dtype=np.float64),
        )
        for index in range(3)
    ]
    handler = MATHandler(file_path=None, data=signals)
    vstack = VStackPatternElement(pattern=r"(channel)_(\d+)", signal_name=1, axes=[2])

    result = handler.get(vstack_pattern=[vstack])

    assert result is not None
    stacked = [signal for signal in result if signal.label == "channel"]
    assert len(stacked) == 1
    assert stacked[0].ndim == 2


def test_mat_handler_get_ignores_source_priority(tmp_path: Path):
    """get() accepts source_priority for interface compatibility but ignores it.

    MATI does not persist source metadata, so read signals have source None and
    no priority selection can be applied.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "source_priority.mat"
    _write_mat(file_path, [_make_scalar_signal("speed")])
    handler = MATHandler(file_path=file_path)

    result = handler.get(source_priority=["primary", "secondary"])

    assert result is not None
    assert [signal.label for signal in result] == ["speed"]
    assert result[0].source is None


def test_mat_handler_get_sources_respects_label_filter():
    """Inherited get_sources() respects the handler label filter."""
    signals = [
        _make_scalar_signal("sig_a", source="source_a"),
        _make_scalar_signal("sig_b", source="source_b"),
    ]
    handler = MATHandler(file_path=None, data=signals, label_filter=["^sig_a$"])

    assert handler.get_sources() == {"source_a"}


def test_mat_handler_get_sources_reads_missing_source_as_none(tmp_path: Path):
    """Signals read from MAT files have no source metadata and report None.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "source_none.mat"
    _write_mat(file_path, [_make_scalar_signal("sig_a", source="ignored")])

    assert MATHandler(file_path=file_path).get_sources() == {None}


# TEST: file layouts
@patch(
    "ares.interface.data.mat_handler.MatInterface.get",
    wraps=MatInterface.get,
)
def test_mat_handler_init_loads_file_eagerly(get_mock, tmp_path: Path):
    """MATHandler reads the whole file during initialization.

    Args:
        get_mock (Mock): Patched MatInterface.get.
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "eager.mat"
    _write_mat(file_path, [_make_scalar_signal("eager_signal")])

    handler = MATHandler(file_path=file_path)

    assert get_mock.call_count == 1
    assert [signal.label for signal in handler.data] == ["eager_signal"]
    assert handler._available_signals == {"eager_signal"}


@patch(
    "ares.interface.data.mat_handler.MatInterface.get",
    wraps=MatInterface.get,
)
def test_mat_handler_init_with_struct_list(get_mock, tmp_path: Path):
    """struct_list passed to __init__ selects signals from the given structs.

    Args:
        get_mock (Mock): Patched MatInterface.get.
        tmp_path (Path): Temporary directory for the MAT file.
    """
    file_path = tmp_path / "struct.mat"
    _write_mat(file_path, [_make_scalar_signal("dummy")])
    with h5py.File(file_path, "r+") as file:
        del file["dummy"]
        struct_group = file.create_group("my_struct")
        signal_group = struct_group.create_group("sig_in_struct")
        signal_group.create_dataset("Time", data=np.array([0.0, 1.0]))
        signal_group.create_dataset("Data", data=np.array([7.0, 8.0]))

    handler = MATHandler(file_path=file_path, struct_list=["my_struct"])
    first = handler.get()
    second = handler.get()

    assert first is not None
    assert second is not None
    assert [signal.label for signal in first] == ["sig_in_struct"]
    np.testing.assert_array_equal(first[0].value, np.array([7.0, 8.0]))
    assert get_mock.call_count == 1


def test_mat_handler_skips_signal_without_timestamps(tmp_path: Path, caplog):
    """Signals without timestamps are skipped with a warning.

    Args:
        tmp_path (Path): Temporary directory for the MAT file.
        caplog: Pytest log capture fixture.
    """
    file_path = tmp_path / "flat_no_time.mat"
    _write_mat(file_path, [_make_scalar_signal("dummy")])
    with h5py.File(file_path, "r+") as file:
        del file["dummy"]
        file.create_dataset("flat_signal", data=np.array([1.0, 2.0]))

    result = MATHandler(file_path=file_path).get()

    assert result is None
    assert "has no timestamps or values and is skipped" in caplog.text


# TEST: add()
def test_mat_handler_add_extends_data():
    """add() appends AresSignal objects to handler.data."""
    handler = MATHandler(file_path=None)
    assert handler.data == []
    sig1 = _make_scalar_signal("s1")
    sig2 = _make_scalar_signal("s2")

    handler.add([sig1])
    handler.add([sig2])

    assert handler.data == [sig1, sig2]


def test_mat_handler_init_with_data_calls_add():
    """Passing data= to __init__ is equivalent to calling add() afterwards."""
    sig = _make_scalar_signal("s")
    handler = MATHandler(file_path=None, data=[sig])
    assert handler.data == [sig]


def test_mat_handler_add_updates_available_signals():
    """add() records each label once in the available-signals set.

    Regression test ensuring MATHandler keeps parity with MF4Handler when
    tracking available signals for duplicate labels.
    """
    first = _make_scalar_signal("sig_a", source="source_a")
    duplicate = _make_scalar_signal("sig_a", source="source_b")
    second = _make_scalar_signal("sig_b")

    handler = MATHandler(file_path=None)
    handler.add([first])
    handler.add([duplicate, second])

    assert isinstance(handler._available_signals, set)
    assert handler._available_signals == {"sig_a", "sig_b"}

    result = handler.get()
    assert result is not None
    assert sorted(signal.label for signal in result) == ["sig_a", "sig_a", "sig_b"]


def test_mat_handler_add_keeps_duplicate_labels():
    """add() keeps every signal sharing a label for consumer-side resolution."""
    first = _make_scalar_signal("dup_signal", source="source_a")
    last = _make_scalar_signal("dup_signal", source="source_b")
    handler = MATHandler(file_path=None, data=[first, last])

    result = handler.get()

    assert result is not None
    assert len(result) == 2
    assert {signal.source for signal in result} == {"source_a", "source_b"}


def test_mat_handler_add_2d_and_3d_signals():
    """add() supports scalar, 2D and 3D signal values in memory."""
    timestamps = np.array([0.0, 1.0, 2.0], dtype=np.float32)
    signals = [
        AresSignal(
            label="scalar",
            timestamps=timestamps,
            value=np.arange(3, dtype=np.float32),
        ),
        AresSignal(
            label="array_2d",
            timestamps=timestamps,
            value=np.arange(6, dtype=np.float32).reshape(3, 2),
        ),
        AresSignal(
            label="array_3d",
            timestamps=timestamps,
            value=np.arange(12, dtype=np.float32).reshape(3, 2, 2),
        ),
    ]
    handler = MATHandler(file_path=None, data=signals)

    result = handler.get()

    assert result is not None
    assert [signal.label for signal in result] == [
        "scalar",
        "array_2d",
        "array_3d",
    ]
