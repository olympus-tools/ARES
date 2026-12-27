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

import os
import subprocess
import sys

import pytest
from typeguard import TypeCheckError

from ares.utils.typechecked_dev import TYPEGUARD_ENV, typechecked_dev


def _double(value: int) -> int:
    """Double a value.

    Args:
        value (int): Input value.

    Returns:
        int: Doubled value.
    """
    return value * 2


# TEST: typechecked_dev
@pytest.mark.parametrize("env_value", [None, "1", "true", ""])
def test_typechecked_dev_is_off_by_default(monkeypatch, env_value):
    """Functions stay unchanged unless type checking is enabled.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets the environment variable.
        env_value (str | None): Value of the variable, None if it is not set.
    """
    if env_value is None:
        monkeypatch.delenv(TYPEGUARD_ENV, raising=False)
    else:
        monkeypatch.setenv(TYPEGUARD_ENV, env_value)

    assert typechecked_dev(_double) is _double


def test_typechecked_dev_checks_types_if_enabled(monkeypatch):
    """Wrong argument types are reported if type checking is enabled.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets the environment variable.
    """
    monkeypatch.setenv(TYPEGUARD_ENV, "0")
    checked = typechecked_dev(_double)

    assert checked(2) == 4
    with pytest.raises(TypeCheckError):
        checked("text")


def test_typechecked_dev_is_off_in_frozen_environment(monkeypatch):
    """Executables run without type checking, even if it is enabled.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets the environment and the frozen flag.
    """
    monkeypatch.setenv(TYPEGUARD_ENV, "0")
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    assert typechecked_dev(_double) is _double


@pytest.mark.parametrize(
    "env_value, expected",
    [(None, "False"), ("1", "False"), ("true", "False"), ("", "False"), ("0", "True")],
)
def test_typeguard_is_only_loaded_if_enabled(env_value, expected):
    """A normal installation runs ARES and DCMI without loading typeguard.

    Args:
        env_value (str | None): Value of the variable, None if it is not set.
        expected (str): Whether typeguard is loaded.
    """
    env = {k: v for k, v in os.environ.items() if k != TYPEGUARD_ENV}
    if env_value is not None:
        env[TYPEGUARD_ENV] = env_value
    code = (
        "import sys, ares.cli.ares, ares.core.pipeline; "
        "print('dcmi' in sys.modules, 'typeguard' in sys.modules)"
    )

    result = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["True", expected]
