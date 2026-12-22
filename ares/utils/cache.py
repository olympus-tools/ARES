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
from pathlib import Path

from ares.utils.decorators import error_msg
from ares.utils.logger import create_logger
from ares.utils.typechecked_dev import typechecked_dev as typechecked

# environment variable to override the cache directory
CACHE_ENV = "ARES_CACHE"
# filename prefix of cached simulation runner libraries
SIM_RUNNER_LIBRARY_PREFIX = "sim_interface-"

logger = create_logger(name=__name__)


@error_msg(
    exception_msg="Failed to resolve ARES cache using ARES_CACHE, LOCALAPPDATA, or XDG_CACHE_HOME.",
    log=logger,
)
@typechecked
def ares_cache_dir() -> Path:
    """Resolve the ARES user cache directory.

    Can be overridden via the environment variable 'ARES_CACHE'.

    Returns:
        Path: Cache directory (not guaranteed to exist).
    """
    override = os.environ.get(CACHE_ENV)
    if override:
        return Path(override).expanduser()

    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "ares"
