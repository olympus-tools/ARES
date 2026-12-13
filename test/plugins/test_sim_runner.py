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

Copyright 2025 olympus-tools contributors. Dependencies and licenses
are listed in the NOTICE file:

    https://github.com/olympus-tools/ARES/blob/master/NOTICE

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
import os
import subprocess
import time
import weakref
from pathlib import Path

import numpy as np
import pytest

from ares.interface.data.ares_signal import AresSignal
from ares.plugins.sim_interface import (
    SignalBinding,
    SignalListBuffer,
    SimulationRunner,
)
from ares.plugins.simunit import SimUnit

C_SIM_UNIT = r"""
#include <stdint.h>

float g_in1 = 0.0f;
float g_in2 = 4.0f;
int32_t g_scalar_in = 0;
uint32_t g_arr_in[3] = {0, 0, 0};
double g_out1 = 0.0;
uint32_t g_arr_out[3] = {0, 0, 0};
int32_t g_inout = 0;

void ares_simunit_init_1(void) {
  g_out1 = 0.0;
  g_inout = 0;
}

void ares_simunit_cyclical_1(void) {
  g_out1 += (double)g_in1 * (double)g_in2 + (double)g_scalar_in;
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
        "g_scalar_in": {"type": "in", "datatype": "int32", "size": []},
        "g_arr_in": {
            "type": "in",
            "datatype": "uint32",
            "size": [3],
            "mapping_alternatives": [[7, 8, 9]],
        },
        "g_out1": {"type": "out", "datatype": "double", "size": []},
        "g_arr_out": {"type": "out", "datatype": "uint32", "size": [3]},
        "g_inout": {"type": "inout", "datatype": "int32", "size": []},
    },
    "parameters": {},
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
    monkeypatch.setenv("ARES_SIM_RUNNER_CACHE", str(tmp_path / "cache"))
    sim_unit = SimUnit(file_path=lib_path, dd_path=lib_path.with_suffix(".dd.json"))
    if force != "python" and sim_unit._sim_runner is None:
        pytest.fail(
            "C runner not active; test would compare the Python loop with itself."
        )
    results = sim_unit.run(data=_inputs(n_steps=n_steps), parameters=[])
    return {signal.label: signal.value for signal in results}


def _make_sim_unit(
    monkeypatch, tmp_path: Path, lib_path: Path, force: str = "python"
) -> SimUnit:
    monkeypatch.setenv("ARES_SIM_RUNNER", force)
    monkeypatch.setenv("ARES_SIM_RUNNER_CACHE", str(tmp_path / "cache"))
    return SimUnit(file_path=lib_path, dd_path=lib_path.with_suffix(".dd.json"))


def test_runner_and_python_loop_are_equivalent(monkeypatch, tmp_path, built_sim_unit):
    python_result = _run(monkeypatch, tmp_path, built_sim_unit, force="python")
    runner_result = _run(monkeypatch, tmp_path, built_sim_unit, force="crunner")

    assert python_result.keys() == runner_result.keys()
    for label, python_value in python_result.items():
        np.testing.assert_array_equal(python_value, runner_result[label])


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

    assert set(mapped.signals) == {"g_in1", "g_in2", "g_scalar_in", "g_arr_in"}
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


def test_c_runner_marks_static_inputs_write_once(monkeypatch, tmp_path, built_sim_unit):
    """The C bindings must carry write_once for static 'in' signals only."""
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit, force="crunner")
    assert sim_unit._sim_runner is not None
    captured: dict[str, SignalListBuffer] = {}
    original_run = sim_unit._sim_runner.run

    def spy(**kwargs):
        captured["inputs"] = kwargs["inputs"]
        return original_run(**kwargs)

    monkeypatch.setattr(sim_unit._sim_runner, "run", spy)
    sim_unit.run(data=_inputs(n_steps=7), parameters=[])

    write_once = [binding.write_once for binding in captured["inputs"]._bindings]
    assert write_once == [False, True, False, True]


def test_build_binding_rejects_mismatched_trailing_shape(
    monkeypatch, tmp_path, built_sim_unit
):
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    value = np.zeros((5, 4), dtype=np.uint32)

    with pytest.raises(ValueError, match="trailing shape"):
        sim_unit._build_binding("g_arr_in", sim_unit._dd.signals["g_arr_in"], value, 5)


def test_build_binding_rejects_wrong_dtype_itemsize(
    monkeypatch, tmp_path, built_sim_unit
):
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    value = np.zeros((5,), dtype=np.float64)

    with pytest.raises(TypeError, match="itemsize"):
        sim_unit._build_binding("g_in1", sim_unit._dd.signals["g_in1"], value, 5)


def test_build_binding_rejects_non_contiguous_buffer(
    monkeypatch, tmp_path, built_sim_unit
):
    sim_unit = _make_sim_unit(monkeypatch, tmp_path, built_sim_unit)
    value = np.zeros((5, 6), dtype=np.uint32)[:, ::2]

    with pytest.raises(ValueError, match="C-contiguous"):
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

    with pytest.raises(ValueError, match="trailing shape"):
        sim_unit.run(data=data, parameters=[])


def test_invalid_runner_override_is_rejected(monkeypatch):
    monkeypatch.setenv("ARES_SIM_RUNNER", "nonsense")
    with pytest.raises(ValueError, match="ARES_SIM_RUNNER"):
        SimulationRunner.load()


def test_missing_compiler_falls_back_to_python_runner(
    monkeypatch, tmp_path, built_sim_unit
):
    monkeypatch.setenv("ARES_SIM_RUNNER", "auto")
    monkeypatch.setenv("ARES_SIM_RUNNER_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(SimulationRunner, "_get_compiler", staticmethod(lambda: None))

    sim_unit = SimUnit(
        file_path=built_sim_unit, dd_path=built_sim_unit.with_suffix(".dd.json")
    )
    assert sim_unit._sim_runner is None
    results = sim_unit.run(data=_inputs(n_steps=11), parameters=[])
    assert {signal.label for signal in results} == {"g_out1", "g_arr_out", "g_inout"}


def test_forced_runner_without_compiler_raises(monkeypatch, tmp_path, built_sim_unit):
    monkeypatch.setenv("ARES_SIM_RUNNER", "crunner")
    monkeypatch.setenv("ARES_SIM_RUNNER_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(SimulationRunner, "_get_compiler", staticmethod(lambda: None))

    with pytest.raises(RuntimeError, match="requires the C simulation runner"):
        SimUnit(
            file_path=built_sim_unit, dd_path=built_sim_unit.with_suffix(".dd.json")
        )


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
    monkeypatch.setenv("ARES_SIM_RUNNER_CACHE", str(tmp_path / "cache"))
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
