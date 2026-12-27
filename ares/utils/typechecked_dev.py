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

# INFO: Dependency-free module (no ARES imports). It is imported by the logger,
# which must stay independent of ``ares.utils.decorators`` (that module imports the logger).

# standard includes
import os
import sys
from collections.abc import Callable
from typing import Any

TYPEGUARD_ENV = "ARES_DISABLE_TYPEGUARD"
if os.environ.get(TYPEGUARD_ENV) != "0":
    os.environ[TYPEGUARD_ENV] = "1"


def typechecked_dev(func: Callable[..., Any]) -> Callable[..., Any]:
    """Applies typeguard's @typechecked only if runtime type checking is enabled.

    Runtime type checking is meant for development and off by default. Set
    ARES_DISABLE_TYPEGUARD=0 before ARES is imported to enable it, as the tests do. In
    frozen environments (PyInstaller) it is always off.

    Args:
        func (Callable): The function to decorate.

    Returns:
        Callable: The decorated function (with or without type checking).
    """
    if getattr(sys, "frozen", False) or os.environ.get(TYPEGUARD_ENV) != "0":
        return func

    # INFO: Imported lazily so typeguard is not loaded when type checking is disabled.
    from typeguard import typechecked

    return typechecked(func)
