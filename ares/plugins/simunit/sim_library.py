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

import ctypes
from itertools import chain
from pathlib import Path
from typing import Any

from ares.pydantic_models.datadictionary_model import DataDictionaryModel
from ares.utils.logger import create_logger
from ares.utils.typechecked_dev import typechecked_dev as typechecked

logger = create_logger(name=__name__)

# ctypes types for every Data Dictionary datatype. Kept in a lightweight module
# so validating a library in a worker process does not import simulation data
# handlers or NumPy-based signal classes.
CTYPES: dict[str, type] = {
    "float": ctypes.c_float,
    "double": ctypes.c_double,
    "bool": ctypes.c_bool,
    "int8": ctypes.c_int8,
    "int16": ctypes.c_int16,
    "int32": ctypes.c_int32,
    "int64": ctypes.c_int64,
    "uint8": ctypes.c_uint8,
    "uint16": ctypes.c_uint16,
    "uint32": ctypes.c_uint32,
    "uint64": ctypes.c_uint64,
}


@typechecked
def load_library(file_path: Path) -> ctypes.CDLL:
    """Loads a shared library file using ctypes.

    Args:
        file_path (Path): Path to the shared library.

    Returns:
        ctypes.CDLL: The loaded shared library.
    """
    library = ctypes.CDLL(file_path)
    logger.info(f"Library '{file_path}' successfully loaded.")
    return library


@typechecked
def setup_c_interface(
    library: ctypes.CDLL, dd: DataDictionaryModel, file_path: Path
) -> dict[str, Any]:
    """Maps Data Dictionary globals to their ctypes objects in a loaded library.

    Args:
        library (ctypes.CDLL): Loaded simulation-unit shared library.
        dd (DataDictionaryModel): Validated Data Dictionary.
        file_path (Path): Shared library path used for error messages.

    Returns:
        dict[str, Any]: ctypes objects keyed by Data Dictionary element name.
    """
    dll_interface: dict[str, Any] = {}
    missing_variables: list[str] = []

    for dd_element_name, dd_element_value in chain(
        (dd.signals or {}).items(), (dd.parameters or {}).items()
    ):
        datatype = dd_element_value.datatype
        size = dd_element_value.size
        ctypes_type = CTYPES[datatype]

        for dimension in reversed(size):
            ctypes_type *= dimension

        try:
            dll_interface[dd_element_name] = ctypes_type.in_dll(
                library, dd_element_name
            )
        except ValueError:
            # ctypes raises ValueError for symbols the library does not export
            missing_variables.append(dd_element_name)
            continue
        logger.debug(
            f"Data dictionary variable '{dd_element_name}' defined with datatype '{datatype}' and size '{size}' found successfully in simulation unit.",
        )

    if missing_variables:
        raise ValueError(
            f"Data dictionary variables not found in '{file_path}': "
            f"{', '.join(missing_variables)}"
        )
    if not dll_interface:
        logger.debug("The data dictionary declares no signals or parameters.")
    return dll_interface


@typechecked
def setup_sim_functions(
    library: ctypes.CDLL, dd: DataDictionaryModel, file_path: Path
) -> tuple[list[Any], list[Any]]:
    """Binds initialization and cyclical simulation functions from a library.

    Args:
        library (ctypes.CDLL): Loaded simulation-unit shared library.
        dd (DataDictionaryModel): Validated Data Dictionary.
        file_path (Path): Shared library path used for error messages.

    Returns:
        tuple[list[Any], list[Any]]: Initialization and cyclical ctypes functions.
    """
    if dd.execution_order:
        function_names_init = dd.execution_order.initialization or []
        function_names_cyclical = dd.execution_order.cyclical or ["ares_simunit"]
    else:
        function_names_init = []
        function_names_cyclical = ["ares_simunit"]

    sim_functions_init: list[Any] = []
    for function_name in function_names_init:
        sim_functions_init.append(_bind_sim_function(library, function_name, file_path))
        logger.debug(
            f"Ares simulation unit initialization function '{function_name}' successfully set up.",
        )

    sim_functions_cyclical: list[Any] = []
    for function_name in function_names_cyclical:
        sim_functions_cyclical.append(
            _bind_sim_function(library, function_name, file_path)
        )
        logger.debug(
            f"Ares simulation unit cyclical function '{function_name}' successfully set up.",
        )
    return sim_functions_init, sim_functions_cyclical


@typechecked
def _bind_sim_function(
    library: ctypes.CDLL, function_name: str, file_path: Path
) -> Any:
    """Looks up one simulation function and configures its ctypes signature.

    Args:
        library (ctypes.CDLL): Loaded simulation-unit shared library.
        function_name (str): Exported simulation function name.
        file_path (Path): Shared library path used for error messages.

    Returns:
        Any: Callable ctypes function without arguments and without return value.
    """
    try:
        sim_function = getattr(library, function_name)
    except AttributeError as error:
        raise AttributeError(
            f"Ares simulation function '{function_name}' not found in '{file_path}'."
        ) from error
    sim_function.argtypes = []
    sim_function.restype = None
    return sim_function


@typechecked
def validate_library(file_path: Path, dd: DataDictionaryModel):
    """Validates that a library exports every symbol declared in the Data Dictionary.

    Runs in a short-lived worker process so the simulation library never stays
    loaded in the parent process.

    Args:
        file_path (Path): Path to the simulation-unit shared library.
        dd (DataDictionaryModel): Validated Data Dictionary.
    """
    library = load_library(file_path)
    setup_c_interface(library, dd, file_path)
    setup_sim_functions(library, dd, file_path)
