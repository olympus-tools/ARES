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

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from ares.utils.decorators import safely_run
from ares.utils.logger import create_logger
from ares.utils.typechecked_dev import typechecked_dev as typechecked

logger = create_logger(name=__name__)


@dataclass
class AresParameter:
    """A class to handle simulation parameters with numpy arrays of different dimensions.

    This class provides a unified interface for handling simulation parameters
    that can be scalar values, 1D arrays, or 2D arrays. It automatically
    converts input values to numpy arrays. Maps are stored as `value[x][y]`: the first
    index belongs to `name_breakpoints_1`, the second one to `name_breakpoints_2`.

    Attributes:
        label (str): Name or identifier of the parameter (required).
        value (npt.NDArray): The parameter value as numpy array - can be scalar (0D), 1D, or 2D (required).
        name_breakpoints_1 (str | None): Optional name of the first breakpoint axis (for 1D or 2D parameters).
        name_breakpoints_2 (str | None): Optional name of the second breakpoint axis (for 2D parameters).
        description (str | None): Optional textual description of the parameter.
        source (str | None): Optional source or origin of the parameter data.
        unit (str | None): Optional physical unit of the parameter (e.g., 'km/h', '°C', 'm/s').
    """

    label: str
    value: npt.NDArray
    name_breakpoints_1: str | None = None
    name_breakpoints_2: str | None = None
    description: str | None = None
    source: str | None = None
    unit: str | None = None

    def __post_init__(self) -> None:
        """Post-initialization processing.

        Converts the value to a numpy array if it isn't one already.
        Accepts scalars, lists, tuples, and existing numpy arrays.
        """
        if not isinstance(self.value, np.ndarray):
            self.value = np.array(self.value)

    @property
    def dtype(self) -> np.dtype:
        """Returns the numpy dtype of the parameter value.

        Returns:
            np.dtype: The data type of the underlying numpy array (e.g., float64, int32).
        """
        return self.value.dtype

    @property
    def shape(self) -> tuple:
        """Returns the shape of the parameter value.

        Returns:
            tuple: The shape of the underlying numpy array.
                   () for scalar, (n,) for 1D array, (m, n) for 2D array.
        """
        return self.value.shape

    @property
    def ndim(self) -> int:
        """Returns the number of dimensions of the parameter value.

        Returns:
            int: The number of dimensions of the underlying numpy array.
                 0 for scalar, 1 for 1D array, 2 for 2D array.
        """
        return self.value.ndim

    @safely_run(
        default_return=None,
        exception_msg="Typecast for this parameter could not be executed.",
        log=logger,
        instance_el=["label"],
    )
    @typechecked
    def dtype_cast(self, dtype: np.dtype | type[np.generic]) -> None:
        """Cast the parameter value to a specified numpy dtype.

        Converts the value array to the target dtype only if the current dtype
        differs from the target dtype. Does nothing if dtypes already match.

        Args:
            dtype (np.dtype | type[np.generic]): Target numpy data type
                (e.g., np.float32, np.int64, np.dtype('float64')).

        """
        target_dtype = np.dtype(dtype)

        if self.dtype != target_dtype:
            curr_datatype = self.dtype
            self.value = self.value.astype(target_dtype)
            logger.debug(
                f"Parameter '{self.label}' cast from {curr_datatype} to {target_dtype}."
            )
