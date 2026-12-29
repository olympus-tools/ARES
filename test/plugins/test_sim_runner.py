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

import gc
import json
import logging
import os
import re
import shutil
import subprocess
import time
import weakref
from pathlib import Path

import numpy as np
import pytest

from ares.interface.data.ares_data_interface import AresDataInterface
from ares.interface.data.ares_signal import AresSignal
from ares.interface.parameter.ares_parameter import AresParameter
from ares.interface.plugin.ares_plugin_interface import AresPluginInterface
from ares.plugins.simunit import simunit as simunit_module
from ares.plugins.simunit.sim_interface import (
    GFUNCTYPE,
    SignalBinding,
    SignalListBuffer,
    SimulationRunner,
)
from ares.plugins.simunit.simunit import SimUnit, _StepProgress
from ares.pydantic_models.workflow_model import SimUnitElement

C_SIM_UNIT = r"""
#include <stdint.h>

float g_in1 = 0.0f;
float g_in2 = 4.0f;
float g_alias_in = 0.0f;
int32_t g_scalar_in = 0;
uint32_t g_arr_in[3] = {0, 0, 0};
double g_out1 = 0.0;
float g_alias_out = 0.0f;
uint32_t g_arr_out[3] = {0, 0, 0};
int32_t g_inout = 0;
float g_param_keep = 1.0f;
float g_param_const = 1.0f;
uint32_t g_param_arr[3] = {5, 6, 7};

void ares_simunit_init_1(void) {
  g_out1 = 0.0;
  g_alias_out = 0.0f;
  g_inout = 0;
}

void ares_simunit_cyclical_1(void) {
  g_out1 += (double)g_in1 * (double)g_in2 + (double)g_scalar_in;
  g_alias_out = g_alias_in;
  for (int i = 0; i < 3; i++) {
    g_arr_out[i] = g_arr_in[i] + 1u;
  }
  g_inout += 1;
}
"""

DD = {
    "execution_order": {
        "initialization": ["ares_simunit_init_1"],
        "cyclical": ["ares_simunit_cyclical_1"],
    },
    "signals": {
        "g_in1": {"type": "in", "datatype": "float", "size": []},
        "g_in2": {
            "type": "in",
            "datatype": "float",
            "size": [],
            "mapping_alternatives": [4.0],
        },
        "g_alias_in": {
            "type": "in",
            "datatype": "float",
            "size": [],
            "mapping_alternatives": ["g_scalar_in"],
        },
        "g_scalar_in": {"type": "in", "datatype": "int32", "size": []},
        "g_arr_in": {
            "type": "in",
            "datatype": "uint32",
            "size": [3],
            "mapping_alternatives": [[7, 8, 9]],
        },
        "g_out1": {"type": "out", "datatype": "double", "size": []},
        "g_alias_out": {"type": "out", "datatype": "float", "size": []},
        "g_arr_out": {"type": "out", "datatype": "uint32", "size": [3]},
        "g_inout": {"type": "inout", "datatype": "int32", "size": []},
    },
    "parameters": {
        "g_param_keep": {"datatype": "float", "size": []},
        "g_param_const": {
            "datatype": "float",
            "size": [],
            "mapping_alternatives": [3.5],
        },
        "g_param_arr": {
            "datatype": "uint32",
            "size": [3],
            "mapping_alternatives": ["param_arr_source"],
        },
    },
}


@pytest.fixture
def built_sim_unit(tmp_path: Path) -> Path:
    """Compiles a tiny simulation unit next to its Data Dictionary."""
    compiler = SimulationRunner._get_compiler()
    if compiler is None:
        pytest.skip("No C compiler available to build the simulation unit.")

    lib_path = tmp_path / "sim_unit.so"
    src_path = tmp_path / "sim_unit.c"
    src_path.write_text(C_SIM_UNIT)
    subprocess.run(
        [compiler, "-shared", "-fPIC", "-O2", "-o", str(lib_path), str(src_path)],
        check=True,
        capture_output=True,
    )
    dd_path = tmp_path / "sim_unit.dd.json"
    dd_path.write_text(json.dumps(DD))
    return lib_path


def _inputs(n_steps: int) -> list[AresSignal]:
    timestamps = np.arange(n_steps, dtype=np.float32)
    return [
        AresSignal(
            label="g_in1",
            value=np.linspace(0.0, 1.0, n_steps, dtype=np.float32),
            timestamps=timestamps,
        ),
        AresSignal(
            label="g_scalar_in",
            value=np.arange(n_steps, dtype=np.int32) % 3,
            timestamps=timestamps,
        ),
    ]


def _run(
    monkeypatch, tmp_path: Path, lib_path: Path, force: str, n_steps: int = 11
) -> dict[str, np.ndarray]:
    monkeypatch.setenv("ARES_SIM_RUNNER", force)
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    sim_unit = SimUnit(file_path=lib_path, dd_path=lib_path.with_suffix(".dd.json"))
    if force != "python" and sim_unit._sim_runner is None:
        pytest.fail(
            "C runner not active; test would compare the Python loop with itself."
        )
    results = sim_unit.run(data=_inputs(n_steps=n_steps), parameters=[])
    return {signal.label: signal.value for signal in results}


def _build_sim_unit_library(
    tmp_path: Path,
    name: str,
    source: str,
    dd: dict,
    *,
    suffix: str = ".c",
    compiler: str | None = None,
) -> Path:
    """Compiles a custom simulation unit and writes its Data Dictionary."""
    if compiler is None:
        compiler = SimulationRunner._get_compiler()
    if compiler is None:
        pytest.skip("No compiler available to build the simulation unit.")
    lib_path = tmp_path / f"{name}.so"
    src_path = tmp_path / f"{name}.{suffix.lstrip('.')}"
    src_path.write_text(source)
    subprocess.run(
        [compiler, "-shared", "-fPIC", "-O2", "-o", str(lib_path), str(src_path)],
        check=True,
        capture_output=True,
    )
    lib_path.with_suffix(".dd.json").write_text(json.dumps(dd))
    return lib_path


def _make_sim_unit(
    monkeypatch, tmp_path: Path, lib_path: Path, force: str = "python"
) -> SimUnit:
    """Builds a library-bound unit in this process for testing local helpers.

    Constructing a normal SimUnit spawns a validation process, which is covered by
    the constructor and public ``run`` tests. Tests that exercise mapping and local
    execution helpers do not need that extra process per case.
    """
    monkeypatch.setenv("ARES_SIM_RUNNER", force)
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    return SimUnit._load_execution_unit(
        file_path=lib_path,
        dd_path=lib_path.with_suffix(".dd.json"),
        dd=None,
        source_name=None,
        use_c_runner=force != "python",
    )


def _run_local(
    sim_unit: SimUnit,
    n_steps: int = 11,
    data: list[AresSignal] | None = None,
    parameters: list[AresParameter] | None = None,
) -> dict[str, np.ndarray]:
    """Runs the worker-side execution method without spawning another process."""
    results = sim_unit._run_local(
        data=data if data is not None else _inputs(n_steps=n_steps),
        parameters=parameters if parameters is not None else [],
        progress_callback=lambda _: None,
    )
    return {signal.label: signal.value for signal in results}


def test_runner_and_python_loop_are_equivalent(monkeypatch, tmp_path, built_sim_unit):
    python_result = _run(monkeypatch, tmp_path, built_sim_unit, force="python")
    runner_result = _run(monkeypatch, tmp_path, built_sim_unit, force="crunner")

    assert python_result.keys() == runner_result.keys()
    for label, python_value in python_result.items():
        np.testing.assert_array_equal(python_value, runner_result[label])


@pytest.mark.parametrize(
    ("force", "runner_name"),
    [
        ("python", "Simulation variant default python loop is active."),
        ("crunner", "Simulation variant c-runner is active."),
    ],
)
def test_run_logs_selected_runner(
    monkeypatch, tmp_path, built_sim_unit, force, runner_name, caplog
):
    """The log identifies the runner actually used for the simulation."""
    caplog.set_level(logging.INFO, logger="ares.plugins.simunit")

    _run(monkeypatch, tmp_path, built_sim_unit, force=force)

    assert runner_name in caplog.text


def test_signal_list_buffer_keeps_buffers_alive():
    """SignalListBuffer must keep the numpy buffers its C pointers reference."""
    buffer = np.arange(4, dtype=np.float32)
    binding = SignalBinding(buffer=buffer, target_global=0, num_bytes=buffer.nbytes)
    owned = SignalListBuffer([binding])
    buffer_ref = weakref.ref(buffer)

    del buffer, binding
    gc.collect()

    assert buffer_ref() is not None
    assert owned.signal_list.num_signals == 1
    assert owned.signal_list.signals[0].num_bytes == buffer_ref().nbytes


def test_map_sim_input_marks_static_signals(monkeypatch, tmp_path, built_sim_unit):
    """Constants and defaults of pure 'in' signals are reported as static."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    n_steps = 5
    timestamps = np.arange(n_steps, dtype=np.float32)
    data_dict = {signal.label: signal for signal in _inputs(n_steps)}

    mapped = sim_unit._map_sim_input_data(
        data_dict=data_dict, time_steps=n_steps, timestamps=timestamps
    )

    assert set(mapped.signals) == {
        "g_in1",
        "g_in2",
        "g_alias_in",
        "g_scalar_in",
        "g_arr_in",
    }
    assert mapped.static_labels == {"g_in2", "g_arr_in"}


def test_unmapped_inout_is_left_to_the_simulation_unit(
    monkeypatch, tmp_path, built_sim_unit
):
    """Unmapped inout signals must not receive a synthesized per-step input."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    n_steps = 5
    timestamps = np.arange(n_steps, dtype=np.float32)
    data_dict = {signal.label: signal for signal in _inputs(n_steps)}

    mapped = sim_unit._map_sim_input_data(
        data_dict=data_dict, time_steps=n_steps, timestamps=timestamps
    )

    assert "g_inout" not in mapped.signals
    assert "g_inout" not in mapped.static_labels

    results = sim_unit.run(data=_inputs(n_steps=n_steps), parameters=[])
    values = {signal.label: signal.value for signal in results}
    np.testing.assert_array_equal(
        values["g_inout"], np.arange(1, n_steps + 1, dtype=np.int32)
    )


def test_unmapped_in_signal_gets_static_default_zero_and_warns(
    monkeypatch, tmp_path, built_sim_unit
):
    """A pure 'in' signal without source and alternative becomes a static 0 series."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    warnings: list[str] = []
    monkeypatch.setattr(simunit_module.logger, "warning", warnings.append)
    n_steps = 5
    data_dict = {
        signal.label: signal for signal in _inputs(n_steps) if signal.label != "g_in1"
    }

    mapped = sim_unit._map_sim_input_data(
        data_dict=data_dict,
        time_steps=n_steps,
        timestamps=np.arange(n_steps, dtype=np.float32),
    )

    default = mapped.signals["g_in1"]
    assert default.value.shape == (n_steps,)
    assert default.value.dtype == np.float32
    assert not default.value.any()
    assert "g_in1" in mapped.static_labels
    assert len([message for message in warnings if "g_in1" in message]) == 1


def test_signal_and_parameter_alias_resolve_to_the_source_object(
    monkeypatch, tmp_path, built_sim_unit
):
    """Direct hits and string alternatives hand back the provided source objects."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    n_steps = 3
    data_dict = {signal.label: signal for signal in _inputs(n_steps)}
    keep = AresParameter(label="g_param_keep", value=np.array(2.0, dtype=np.float32))
    alias_source = AresParameter(
        label="param_arr_source", value=np.array([1, 2, 3], dtype=np.uint32)
    )

    mapped_signals = sim_unit._map_sim_input_data(
        data_dict=data_dict,
        time_steps=n_steps,
        timestamps=np.arange(n_steps, dtype=np.float32),
    ).signals
    mapped_parameters = sim_unit._map_sim_input_parameters(
        parameter_dict={"g_param_keep": keep, "param_arr_source": alias_source}
    )

    assert mapped_signals["g_in1"] is data_dict["g_in1"]
    assert mapped_signals["g_alias_in"] is data_dict["g_scalar_in"]
    assert mapped_parameters["g_param_keep"] is keep
    assert mapped_parameters["g_param_arr"] is alias_source


def test_parameter_constant_alternative_has_the_dd_dtype_and_values(
    monkeypatch, tmp_path, built_sim_unit
):
    """Array constants keep their values and are cast to the DD dtype."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    sim_unit._dd.parameters["g_param_arr"].mapping_alternatives = [[1, 2, 3]]

    mapped = sim_unit._map_sim_input_parameters(parameter_dict={})

    np.testing.assert_array_equal(
        mapped["g_param_arr"].value, np.array([1, 2, 3], dtype=np.uint32)
    )
    assert mapped["g_param_arr"].value.dtype == np.uint32


def test_scalar_constant_alternative_fills_an_array_parameter(
    monkeypatch, tmp_path, built_sim_unit
):
    """A scalar constant for an array parameter is written to every element."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    sim_unit._dd.parameters["g_param_arr"].mapping_alternatives = [5]

    _run_local(sim_unit, n_steps=3)

    assert list(sim_unit._dll_interface["g_param_arr"]) == [5, 5, 5]


def test_unmapped_parameter_gets_no_value_and_warns_once(
    monkeypatch, tmp_path, built_sim_unit
):
    """Parameters without source and alternative are skipped, not defaulted to 0."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    warnings: list[str] = []
    monkeypatch.setattr(simunit_module.logger, "warning", warnings.append)
    source = AresParameter(
        label="param_arr_source", value=np.array([1, 2, 3], dtype=np.uint32)
    )

    mapped = sim_unit._map_sim_input_parameters(
        parameter_dict={"param_arr_source": source}
    )

    assert set(mapped) == {"g_param_const", "g_param_arr"}
    unmapped_warnings = [message for message in warnings if "g_param_keep" in message]
    assert len(unmapped_warnings) == 1


def test_run_keeps_initial_value_of_unmapped_parameter(
    monkeypatch, tmp_path, built_sim_unit, caplog
):
    """Only mapped parameters are written, the others keep the unit's initial value."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    source = AresParameter(
        label="param_arr_source", value=np.array([1, 2, 3], dtype=np.uint32)
    )

    _run_local(sim_unit, n_steps=3, parameters=[source])

    assert sim_unit._dll_interface["g_param_keep"].value == 1.0
    assert sim_unit._dll_interface["g_param_const"].value == 3.5
    assert list(sim_unit._dll_interface["g_param_arr"]) == [1, 2, 3]
    assert "g_param_keep" in caplog.text


def test_c_runner_marks_static_inputs_write_once(monkeypatch, tmp_path, built_sim_unit):
    """The C bindings must carry write_once for static 'in' signals only."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit, force="crunner")
    assert sim_unit._sim_runner is not None
    captured: dict[str, list[SignalBinding]] = {}
    original_run = sim_unit._sim_runner.run

    def spy(**kwargs):
        captured["inputs"] = kwargs["inputs"]
        return original_run(**kwargs)

    monkeypatch.setattr(sim_unit._sim_runner, "run", spy)
    _run_local(sim_unit, n_steps=7)

    write_once = [binding.write_once for binding in captured["inputs"]]
    assert write_once == [False, True, False, False, True]


def test_c_runner_casts_aliased_input_to_each_dd_dtype(
    monkeypatch, tmp_path, built_sim_unit
):
    """One source signal mapped to two DD entries uses each entry's own dtype."""
    results = _run(monkeypatch, tmp_path, built_sim_unit, force="crunner", n_steps=11)
    expected = (np.arange(11, dtype=np.int32) % 3).astype(np.float32)
    np.testing.assert_array_equal(results["g_alias_out"], expected)


def test_input_keys_list_inputs_and_string_alternatives(
    monkeypatch, tmp_path, built_sim_unit
):
    """Lookup keys cover in/inout signals and string aliases, never outputs."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)

    assert sim_unit.input_keys("signals") == [
        "g_in1",
        "g_in2",
        "g_alias_in",
        "g_scalar_in",
        "g_arr_in",
        "g_inout",
    ]
    assert sim_unit.input_keys("parameters") == [
        "g_param_keep",
        "g_param_const",
        "g_param_arr",
        "param_arr_source",
    ]


def test_write_to_dll_skips_output_signals(monkeypatch, tmp_path, built_sim_unit):
    """Output signals must never be written into the simulation unit's globals."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    output = AresSignal(
        label="g_out1",
        value=np.array([9.0], dtype=np.float64),
        timestamps=np.zeros(1, dtype=np.float32),
    )

    sim_unit._write_base_elements_to_dll(
        base_element_dict={"g_out1": output},
        dd_scope=sim_unit._dd.signals,
        time_step_idx=0,
    )

    assert sim_unit._dll_interface["g_out1"].value == 0.0


def test_run_does_not_change_dtype_of_provided_signals_and_parameters(
    monkeypatch, tmp_path, built_sim_unit
):
    """Casting to the DD dtypes must happen on copies, not on the caller's objects."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    n_steps = 3
    timestamps = np.arange(n_steps, dtype=np.float32)
    signal_float = AresSignal(
        label="g_in1", value=np.linspace(0, 1, n_steps), timestamps=timestamps
    )
    signal_int = AresSignal(
        label="g_scalar_in",
        value=np.arange(n_steps, dtype=np.int64),
        timestamps=timestamps,
    )
    parameter = AresParameter(label="g_param_keep", value=np.array(2.0))

    _run_local(
        sim_unit,
        data=[signal_float, signal_int],
        parameters=[parameter],
    )

    assert signal_float.value.dtype == np.float64
    assert signal_int.value.dtype == np.int64
    assert parameter.value.dtype == np.float64
    assert sim_unit._dll_interface["g_param_keep"].value == 2.0


def test_input_typecast_does_not_mutate_aliased_source(
    monkeypatch, tmp_path, built_sim_unit
):
    """Casting aliased DD entries must not overwrite the shared source signal."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    timestamps = np.arange(3, dtype=np.float32)
    source = AresSignal(
        label="source",
        value=np.array([1.5, 2.5, 3.5], dtype=np.float32),
        timestamps=timestamps,
    )
    sim_input = {"g_in1": source, "g_scalar_in": source}

    result = sim_unit._input_typecast(
        sim_input=sim_input,
        dd_element_dict={
            "g_in1": sim_unit._dd.signals["g_in1"],
            "g_scalar_in": sim_unit._dd.signals["g_scalar_in"],
        },
    )

    np.testing.assert_array_equal(
        result["g_in1"].value, np.array([1.5, 2.5, 3.5], dtype=np.float32)
    )
    np.testing.assert_array_equal(
        result["g_scalar_in"].value, np.array([1, 2, 3], dtype=np.int32)
    )
    assert result["g_in1"].value.dtype == np.float32
    assert result["g_scalar_in"].value.dtype == np.int32
    np.testing.assert_array_equal(
        source.value, np.array([1.5, 2.5, 3.5], dtype=np.float32)
    )
    assert result["g_in1"] is not source
    assert result["g_scalar_in"] is not source


def test_build_binding_rejects_mismatched_trailing_shape(
    monkeypatch, tmp_path, built_sim_unit, caplog
):
    """Logs signal and simulation-unit context for an invalid buffer shape."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    value = np.zeros((5, 4), dtype=np.uint32)

    with pytest.raises(ValueError, match="trailing dimensions"):
        sim_unit._build_binding("g_arr_in", sim_unit._dd.signals["g_arr_in"], value, 5)

    assert "trailing dimensions matching the data dictionary" in caplog.text
    assert "g_arr_in" in caplog.text
    assert "file_path" in caplog.text


def test_build_binding_rejects_wrong_dtype_itemsize(
    monkeypatch, tmp_path, built_sim_unit, caplog
):
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    value = np.zeros((5,), dtype=np.float64)

    with pytest.raises(TypeError, match="dtype must match"):
        sim_unit._build_binding("g_in1", sim_unit._dd.signals["g_in1"], value, 5)

    assert "Signal buffer dtype must match the data dictionary datatype." in caplog.text


def test_build_binding_rejects_wrong_same_width_dtype(
    monkeypatch, tmp_path, built_sim_unit
):
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    value = np.zeros((5,), dtype=np.int32)

    with pytest.raises(TypeError, match="dtype must match"):
        sim_unit._build_binding("g_in1", sim_unit._dd.signals["g_in1"], value, 5)


def test_build_binding_rejects_non_contiguous_buffer(
    monkeypatch, tmp_path, built_sim_unit
):
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    value = np.zeros((5, 6), dtype=np.uint32)[:, ::2]

    with pytest.raises(ValueError, match="C-contiguous storage"):
        sim_unit._build_binding("g_arr_in", sim_unit._dd.signals["g_arr_in"], value, 5)


def test_runner_rejects_mismatched_input_shape(monkeypatch, tmp_path, built_sim_unit):
    """A wrong input shape must fail the run instead of corrupting C memory."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit, force="crunner")
    n_steps = 5
    timestamps = np.arange(n_steps, dtype=np.float32)
    data = _inputs(n_steps)
    data.append(
        AresSignal(
            label="g_arr_in",
            value=np.zeros((n_steps, 4), dtype=np.uint32),
            timestamps=timestamps,
        )
    )

    with pytest.raises(ValueError, match="trailing dimensions matching"):
        sim_unit.run(data=data, parameters=[])


def test_invalid_runner_override_is_rejected(monkeypatch, caplog):
    monkeypatch.setenv("ARES_SIM_RUNNER", "nonsense")
    with pytest.raises(ValueError):
        SimulationRunner.load()
    assert "ARES_SIM_RUNNER='nonsense' is invalid" in caplog.text


@pytest.mark.parametrize("cached_content", [None, b"not a shared library"])
def test_load_recompiles_unusable_cache_without_warning(
    monkeypatch, tmp_path, caplog, cached_content
):
    """
    Tests that a missing or broken cached runner is compiled without warning the
    user, and that a missing one is not even attempted to be loaded.

    Args:
        monkeypatch: pytest fixture to set environment variables.
        tmp_path: pytest fixture providing an empty cache directory.
        caplog: pytest fixture capturing log records.
        cached_content (bytes | None): Content of the cached library, None if missing.
    """
    monkeypatch.setenv("ARES_CACHE", str(tmp_path))
    monkeypatch.setenv("ARES_SIM_RUNNER", "crunner")
    caplog.set_level(logging.DEBUG, logger="ares.plugins.simunit.sim_interface")
    if cached_content is not None:
        SimulationRunner._cached_library_path().write_bytes(cached_content)

    assert SimulationRunner.load() is not None
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    if cached_content is None:
        assert "Loading sim_interface.c library failed" not in caplog.text


def test_cached_library_path_depends_on_source_and_header(monkeypatch, tmp_path):
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    source = tmp_path / "sim_interface.c"
    header = tmp_path / "sim_interface.h"
    source.write_text("/* source */")
    header.write_text("/* header v1 */")
    monkeypatch.setattr(SimulationRunner, "_source_path", staticmethod(lambda: source))
    monkeypatch.setattr(SimulationRunner, "_header_path", staticmethod(lambda: header))

    path_v1 = SimulationRunner._cached_library_path()
    header.write_text("/* header v2 */")
    path_v2 = SimulationRunner._cached_library_path()
    source.write_text("/* changed source */")
    path_v3 = SimulationRunner._cached_library_path()

    assert path_v1 != path_v2
    assert path_v2 != path_v3


def test_missing_interface_header_falls_back_or_raises(monkeypatch, tmp_path, caplog):
    source = tmp_path / "sim_interface.c"
    header = tmp_path / "sim_interface.h"
    source.write_text("")
    monkeypatch.setattr(SimulationRunner, "_source_path", staticmethod(lambda: source))
    monkeypatch.setattr(SimulationRunner, "_header_path", staticmethod(lambda: header))

    monkeypatch.setenv("ARES_SIM_RUNNER", "auto")
    assert SimulationRunner.load() is None

    monkeypatch.setenv("ARES_SIM_RUNNER", "crunner")
    with pytest.raises(RuntimeError):
        SimulationRunner.load()
    assert "requires the C simulation runner" in caplog.text
    assert "sim_interface.h" in caplog.text


def test_compile_handles_timeout(monkeypatch, tmp_path):
    monkeypatch.setattr(SimulationRunner, "_get_compiler", staticmethod(lambda: "cc"))

    def raise_timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="cc", timeout=60)

    monkeypatch.setattr(subprocess, "run", raise_timeout)
    out_path = tmp_path / "cache" / "runner.so"

    assert SimulationRunner._compile(out_path) is False
    assert not out_path.exists()
    assert not list(out_path.parent.glob("*"))


def test_compile_logs_compiler_output_at_info(monkeypatch, tmp_path, caplog):
    """Logs compiler stdout and stderr at INFO when compilation succeeds."""
    monkeypatch.setattr(SimulationRunner, "_get_compiler", staticmethod(lambda: "cc"))
    caplog.set_level(logging.INFO, logger="ares.plugins.simunit.sim_interface")

    def run_compiler(command, **kwargs):
        output_path = Path(command[command.index("-o") + 1])
        output_path.write_bytes(b"compiled")
        return subprocess.CompletedProcess(
            command, 0, stdout="compiler stdout", stderr="compiler stderr"
        )

    monkeypatch.setattr(subprocess, "run", run_compiler)
    out_path = tmp_path / "cache" / "runner.so"

    assert SimulationRunner._compile(out_path) is True
    assert any(
        record.levelname == "INFO"
        and "compiler stdout" in record.message
        and "compiler stderr" in record.message
        for record in caplog.records
    )


def test_compile_logs_failure_output_only_once(monkeypatch, tmp_path, caplog):
    """Logs compiler failure output at INFO without repeating it in the warning."""
    monkeypatch.setattr(SimulationRunner, "_get_compiler", staticmethod(lambda: "cc"))
    caplog.set_level(logging.INFO, logger="ares.plugins.simunit.sim_interface")

    def fail_compilation(command, **kwargs):
        raise subprocess.CalledProcessError(
            returncode=1,
            cmd=command,
            output="compiler stdout",
            stderr="compiler stderr",
        )

    monkeypatch.setattr(subprocess, "run", fail_compilation)
    out_path = tmp_path / "cache" / "runner.so"

    assert SimulationRunner._compile(out_path) is False

    output_records = [
        record
        for record in caplog.records
        if record.levelname == "INFO" and "Compiler output:" in record.message
    ]
    assert len(output_records) == 1
    assert "compiler stdout" in output_records[0].message
    assert "compiler stderr" in output_records[0].message
    warning_records = [
        record for record in caplog.records if record.levelname == "WARNING"
    ]
    assert len(warning_records) == 1
    assert "compiler stdout" not in warning_records[0].message
    assert "compiler stderr" not in warning_records[0].message


def test_compile_handles_cache_directory_error(monkeypatch, tmp_path):
    monkeypatch.setattr(SimulationRunner, "_get_compiler", staticmethod(lambda: "cc"))
    cache_path = tmp_path / "cache"
    cache_path.write_text("not a directory")

    assert SimulationRunner._compile(cache_path / "runner.so") is False


def test_auto_falls_back_on_cache_path_error(monkeypatch, tmp_path):
    monkeypatch.setenv("ARES_SIM_RUNNER", "auto")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))

    def raise_oserror(cls):
        raise OSError("cache unavailable")

    monkeypatch.setattr(
        SimulationRunner, "_cached_library_path", classmethod(raise_oserror)
    )
    assert SimulationRunner.load() is None


def test_forced_runner_raises_on_cache_path_error(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("ARES_SIM_RUNNER", "crunner")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))

    def raise_oserror(cls):
        raise OSError("cache unavailable")

    monkeypatch.setattr(
        SimulationRunner, "_cached_library_path", classmethod(raise_oserror)
    )
    with pytest.raises(RuntimeError):
        SimulationRunner.load()
    assert "requires the C simulation runner" in caplog.text
    assert "could not be built" in caplog.text


def test_runner_accepts_missing_progress_callback(
    monkeypatch, tmp_path, built_sim_unit
):
    monkeypatch.setenv("ARES_SIM_RUNNER", "crunner")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    runner = SimulationRunner.load()
    assert runner is not None
    invoked: list[bool] = []
    callback = GFUNCTYPE(lambda: invoked.append(True))

    runner.run(functions=[callback], sim_steps=1, inputs=[], outputs=[])

    assert invoked == [True]


@pytest.mark.parametrize("sim_steps, functions", [(0, [lambda: None]), (3, [])])
def test_runner_raises_for_invalid_arguments(
    monkeypatch, tmp_path, built_sim_unit, sim_steps, functions, caplog
):
    """The C runner rejects empty work; the failure must surface as RuntimeError."""
    monkeypatch.setenv("ARES_SIM_RUNNER", "crunner")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    runner = SimulationRunner.load()
    assert runner is not None
    c_functions = [GFUNCTYPE(function) for function in functions]

    with pytest.raises(RuntimeError):
        runner.run(functions=c_functions, sim_steps=sim_steps, inputs=[], outputs=[])
    assert "C simulation runner failed with status 1." in caplog.text


class _RecordingProgress:
    """Stands in for AresProgress and records every advance amount."""

    def __init__(self):
        self.amounts: list[int] = []

    def advance(self, amount: int = 1):
        self.amounts.append(amount)


def _step_progress(
    monkeypatch, n_steps: int
) -> tuple[_StepProgress, _RecordingProgress, list[int]]:
    """Builds a _StepProgress and collects the logged percentages."""
    percentages: list[int] = []

    def record(message: str):
        match = re.search(r"Simulation progress: (\d+)%", message)
        if match:
            percentages.append(int(match.group(1)))

    monkeypatch.setattr(simunit_module.logger, "info", record)
    recording = _RecordingProgress()
    step_progress = _StepProgress(
        progress=recording,
        time_steps=n_steps,
        timestamps=np.arange(n_steps, dtype=np.float32),
    )
    return step_progress, recording, percentages


def _c_runner_callback_steps(monkeypatch, tmp_path: Path, n_steps: int) -> list[int]:
    """Returns the step indices at which the real C runner fires its callback."""
    monkeypatch.setenv("ARES_SIM_RUNNER", "crunner")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    runner = SimulationRunner.load()
    assert runner is not None
    steps: list[int] = []

    runner.run(
        functions=[GFUNCTYPE(lambda: None)],
        sim_steps=n_steps,
        inputs=[],
        outputs=[],
        progress_cb=steps.append,
    )

    return steps


def test_step_progress_python_path_completes_bar_and_logs_every_tenth(monkeypatch):
    step_progress, recording, percentages = _step_progress(monkeypatch, 25)

    for _ in range(25):
        step_progress.advance()

    assert sum(recording.amounts) == 25
    assert percentages == list(range(0, 101, 10))


@pytest.mark.parametrize("n_steps", [1, 3, 11, 25, 1000])
def test_step_progress_c_callbacks_match_python_path(
    monkeypatch, tmp_path, built_sim_unit, n_steps
):
    """Both run paths must advance and log identically (guards the C boundary mirror)."""
    python_progress, python_recording, python_percentages = _step_progress(
        monkeypatch, n_steps
    )
    for _ in range(n_steps):
        python_progress.advance()

    c_progress, c_recording, c_percentages = _step_progress(monkeypatch, n_steps)
    for step_idx in _c_runner_callback_steps(monkeypatch, tmp_path, n_steps):
        c_progress.advance_to(step_idx)

    assert sum(c_recording.amounts) == sum(python_recording.amounts) == n_steps
    assert c_percentages == python_percentages


def test_step_progress_finish_fills_only_the_remainder(monkeypatch):
    step_progress, recording, _ = _step_progress(monkeypatch, 10)
    step_progress.advance_to(3)

    step_progress.finish()
    step_progress.finish()

    assert recording.amounts == [4, 6]


def test_missing_compiler_falls_back_to_python_runner(
    monkeypatch, tmp_path, built_sim_unit
):
    monkeypatch.setenv("ARES_SIM_RUNNER", "auto")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(SimulationRunner, "_get_compiler", staticmethod(lambda: None))

    sim_unit = SimUnit(
        file_path=built_sim_unit, dd_path=built_sim_unit.with_suffix(".dd.json")
    )
    assert sim_unit._sim_runner is None
    results = sim_unit.run(data=_inputs(n_steps=11), parameters=[])
    assert {signal.label for signal in results} == {
        "g_out1",
        "g_alias_out",
        "g_arr_out",
        "g_inout",
    }


def test_forced_runner_without_compiler_raises(
    monkeypatch, tmp_path, built_sim_unit, caplog
):
    monkeypatch.setenv("ARES_SIM_RUNNER", "crunner")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(SimulationRunner, "_get_compiler", staticmethod(lambda: None))

    with pytest.raises(RuntimeError):
        SimUnit(
            file_path=built_sim_unit, dd_path=built_sim_unit.with_suffix(".dd.json")
        )
    assert "requires the C simulation runner" in caplog.text
    assert "could not be built" in caplog.text


def test_missing_dd_variables_raise_listing_all_of_them(
    monkeypatch, tmp_path, built_sim_unit
):
    """A DD variable the library does not export must fail on construction."""
    dd = json.loads(json.dumps(DD))
    dd["signals"]["g_missing_in"] = {"type": "in", "datatype": "float", "size": []}
    dd["signals"]["g_missing_out"] = {"type": "out", "datatype": "float", "size": []}
    dd_path = built_sim_unit.with_suffix(".dd.json")
    dd_path.write_text(json.dumps(dd))
    monkeypatch.setenv("ARES_SIM_RUNNER", "python")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))

    with pytest.raises(ValueError, match=r"g_missing_in, g_missing_out"):
        SimUnit(file_path=built_sim_unit, dd_path=dd_path)


ACCUMULATOR_SIM_UNIT = r"""
#include <stdint.h>

int32_t g_step = 0;
int32_t g_out = 0;
static int32_t s_counter = 0;

void ares_simunit(void) {
  s_counter += g_step;
  g_out = s_counter;
}
"""

ACCUMULATOR_DD = {
    "signals": {
        "g_step": {"type": "in", "datatype": "int32", "size": []},
        "g_out": {"type": "out", "datatype": "int32", "size": []},
    },
}

CPP_UNIQUE_SIM_UNIT = r"""
#include <stdint.h>

inline int ares_shared_state = 0;

extern "C" {
int32_t g_out = 0;

void ares_simunit(void) {
  ares_shared_state += 1;
  g_out = ares_shared_state;
}
}
"""

CPP_UNIQUE_DD = {
    "signals": {
        "g_out": {"type": "out", "datatype": "int32", "size": []},
    },
}


def _run_accumulator(sim_unit: SimUnit, step_values: list[int]) -> np.ndarray:
    """Runs the accumulator unit for one input series and returns its output."""
    data = [
        AresSignal(
            label="g_step",
            value=np.array(step_values, dtype=np.int32),
            timestamps=np.arange(len(step_values), dtype=np.float32),
        )
    ]
    results = sim_unit.run(data=data, parameters=[])
    return next(signal.value for signal in results if signal.label == "g_out")


def test_each_run_uses_a_fresh_process_and_resets_c_state(monkeypatch, tmp_path):
    """Runs and units sharing one library must not observe each other's C state."""
    lib_path = _build_sim_unit_library(
        tmp_path, "accumulator", ACCUMULATOR_SIM_UNIT, ACCUMULATOR_DD
    )
    monkeypatch.setenv("ARES_SIM_RUNNER", "python")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    dd_path = lib_path.with_suffix(".dd.json")

    sim_unit = SimUnit(file_path=lib_path, dd_path=dd_path)
    assert sim_unit._library is None
    assert sim_unit._dll_interface == {}

    np.testing.assert_array_equal(
        _run_accumulator(sim_unit, [1, 1, 1]), np.array([1, 2, 3], dtype=np.int32)
    )
    np.testing.assert_array_equal(
        _run_accumulator(sim_unit, [2, 2]), np.array([2, 4], dtype=np.int32)
    )

    other_unit = SimUnit(file_path=lib_path, dd_path=dd_path)
    np.testing.assert_array_equal(
        _run_accumulator(other_unit, [5]), np.array([5], dtype=np.int32)
    )


def test_gnu_unique_symbols_do_not_leak_between_libraries(monkeypatch, tmp_path):
    """Same-named inline C++ globals are isolated across two loaded libraries."""
    cpp_compiler = next(
        (
            candidate
            for candidate in ("g++", "clang++", "c++")
            if shutil.which(candidate) is not None
        ),
        None,
    )
    if cpp_compiler is None:
        pytest.skip("No C++ compiler available to build the simulation units.")
    cpp_compiler = shutil.which(cpp_compiler)

    first_lib = _build_sim_unit_library(
        tmp_path,
        "unique_a",
        CPP_UNIQUE_SIM_UNIT,
        CPP_UNIQUE_DD,
        suffix=".cpp",
        compiler=cpp_compiler,
    )
    second_lib = _build_sim_unit_library(
        tmp_path,
        "unique_b",
        CPP_UNIQUE_SIM_UNIT,
        CPP_UNIQUE_DD,
        suffix=".cpp",
        compiler=cpp_compiler,
    )
    monkeypatch.setenv("ARES_SIM_RUNNER", "python")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))

    first_unit = SimUnit(file_path=first_lib, dd_path=first_lib.with_suffix(".dd.json"))
    second_unit = SimUnit(
        file_path=second_lib, dd_path=second_lib.with_suffix(".dd.json")
    )

    for sim_unit in (first_unit, second_unit):
        results = sim_unit.run(data=None, parameters=[])
        values = {signal.label: signal.value for signal in results}
        np.testing.assert_array_equal(values["g_out"], np.array([1], dtype=np.int32))


def test_run_forwards_worker_logs_and_owns_progress(monkeypatch, tmp_path, caplog):
    """Worker logs and 10% progress updates must be processed by the parent."""
    lib_path = _build_sim_unit_library(
        tmp_path, "accumulator", ACCUMULATOR_SIM_UNIT, ACCUMULATOR_DD
    )
    monkeypatch.setenv("ARES_SIM_RUNNER", "python")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    advances: list[int] = []

    class _RecordingProgress:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def advance(self, amount: int = 1):
            advances.append(amount)

    monkeypatch.setattr(simunit_module, "AresProgress", _RecordingProgress)
    caplog.set_level(logging.INFO, logger="ares.plugins.simunit")
    sim_unit = SimUnit(file_path=lib_path, dd_path=lib_path.with_suffix(".dd.json"))
    caplog.clear()

    _run_accumulator(sim_unit, [1] * 11)

    assert sum(advances) == 11
    assert "Simulation variant default python loop is active." in caplog.text
    assert "ares simulation successfully finished." in caplog.text
    for percentage in range(0, 101, 10):
        assert f"Simulation progress: {percentage}%" in caplog.text


def test_dynamic_plugin_entrypoint_runs_isolated_worker(
    monkeypatch, tmp_path, built_sim_unit
):
    """Loading simunit.py under a dynamic plugin module name still works."""
    monkeypatch.setenv("ARES_SIM_RUNNER", "python")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    dd_path = built_sim_unit.with_suffix(".dd.json")
    element = SimUnitElement(
        name="dynamic-simunit",
        file_path=built_sim_unit,
        data_dictionary=dd_path,
        stepsize=1,
    )
    before = set(AresDataInterface.cache)

    AresPluginInterface(element)

    new_hashes = set(AresDataInterface.cache) - before - {"empty_instance_no_hash"}
    assert len(new_hashes) == 1
    result_data = AresDataInterface.cache[new_hashes.pop()]
    result_signals = result_data.get()
    assert result_signals is not None
    assert {signal.label for signal in result_signals} == {
        "g_out1",
        "g_alias_out",
        "g_arr_out",
        "g_inout",
    }


def test_missing_execution_function_fails_on_construction(
    monkeypatch, tmp_path, built_sim_unit
):
    """A declared simulation function missing from the library must fail eagerly."""
    dd = json.loads(json.dumps(DD))
    dd["execution_order"]["cyclical"] = ["g_missing_function"]
    dd_path = built_sim_unit.with_suffix(".dd.json")
    dd_path.write_text(json.dumps(dd))
    monkeypatch.setenv("ARES_SIM_RUNNER", "python")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))

    with pytest.raises(
        AttributeError, match="Ares simulation function 'g_missing_function' not found"
    ):
        SimUnit(file_path=built_sim_unit, dd_path=dd_path)


@pytest.mark.skipif(
    not os.environ.get("ARES_RUN_SPEED_TEST"),
    reason="Set ARES_RUN_SPEED_TEST=1 to run the timing comparison.",
)
def test_native_runner_is_faster_than_python_loop(
    monkeypatch, tmp_path, built_sim_unit
):
    """Compares both runner modes on the same workload.

    ARES_SIM_RUNNER=crunner steps the whole series inside one C call, while
    ARES_SIM_RUNNER=python performs a ctypes round-trip per step. The margin is
    deliberately loose so loaded machines do not turn this into a flaky test.
    """
    monkeypatch.setenv("ARES_SIM_RUNNER", "crunner")
    monkeypatch.setenv("ARES_CACHE", str(tmp_path / "cache"))
    assert SimulationRunner.load() is not None

    n_steps = 10_000
    start = time.perf_counter()
    python_result = _run(
        monkeypatch, tmp_path, built_sim_unit, force="python", n_steps=n_steps
    )
    python_elapsed = time.perf_counter() - start

    start = time.perf_counter()
    runner_result = _run(
        monkeypatch, tmp_path, built_sim_unit, force="crunner", n_steps=n_steps
    )
    runner_elapsed = time.perf_counter() - start

    assert python_result.keys() == runner_result.keys()
    for label, python_value in python_result.items():
        np.testing.assert_array_equal(python_value, runner_result[label])

    assert python_elapsed > runner_elapsed * 3, (
        f"python={python_elapsed:.3f}s, crunner={runner_elapsed:.3f}s"
    )
