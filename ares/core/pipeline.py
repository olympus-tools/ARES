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
from typing import Any

from ares.core.workflow import Workflow
from ares.interface.data.ares_data_interface import AresDataInterface
from ares.interface.parameter.ares_parameter_interface import AresParamInterface
from ares.interface.plugin.ares_plugin_interface import AresPluginInterface
from ares.pydantic_models.workflow_model import (
    MergeElement,
    PluginElement,
    SimUnitElement,
)
from ares.utils.cache import ares_cache_dir
from ares.utils.decorators import error_msg
from ares.utils.logger import create_logger, logger_workflow_element
from ares.utils.progress import AresProgress

logger = create_logger(name=__name__)


@error_msg(
    exception_msg="Error while executing ARES pipeline.",
    log=logger,
    include_args=["wf_path", "output_dir", "meta_data"],
)
def pipeline(wf_path: Path, output_dir: Path | None, meta_data: dict[str, Any]) -> None:
    """Executes the ARES simulation pipeline based on a defined workflow.

    This function orchestrates the entire simulation process, from data acquisition and
    processing to running simulation units and exporting the final results. It
    iterates through a workflow defined in a JSON file and dynamically manages
    the necessary objects (Data, SimUnit, Parameter, etc.).

    Args:
        wf_path (Path): The absolute path to the workflow's JSON file.
        output_dir (Path | None): The absolute path to the output directory. If `None`,
            results are written to a subdirectory 'output' in the workflow file's directory.
        meta_data (dict[str, Any]): Current ARES and workstation meta data.
    """
    logger.info("ARES pipeline is starting...")
    ares_wf = Workflow(file_path=wf_path)

    if output_dir is None:
        output_dir = Path(wf_path).parent / "output"

    param_storage: dict[str, AresParamInterface] = AresParamInterface.cache
    data_storage: dict[str, AresDataInterface] = AresDataInterface.cache

    progress_label_width = max((len(name) for name in ares_wf.workflow), default=0)

    with AresProgress(
        "Pipeline:", total=len(ares_wf.workflow.keys())
    ) as workflow_progress:
        # evaluation of all sinks, that were found in workflow json files
        for wf_element_value in ares_wf.workflow.values():
            workflow_progress.set_description(
                f"{wf_element_value.name:<{progress_label_width}}"
            )
            logger_workflow_element.set(wf_element_value.name)
            logger.info(f"Processing workflow element: {wf_element_value.name}")

            tmp_param_hash_lists: list[list[str]] = []
            for parameter in getattr(wf_element_value, "parameter", []):
                tmp_param_hash_lists.append(
                    list(ares_wf.workflow[parameter].hash_lists_parameter.keys())
                )
            tmp_data_hash_lists: list[list[str]] = []
            for data in getattr(wf_element_value, "data", []):
                tmp_data_hash_lists.append(
                    list(ares_wf.workflow[data].hash_lists_data.keys())
                )

            # handle workflow elements based on their type
            match wf_element_value.type:
                case "data":
                    AresDataInterface.wf_element_handler(
                        wf_element_value=wf_element_value,
                        input_hash_lists=tmp_data_hash_lists,
                        output_dir=output_dir,
                        meta_data=meta_data,
                    )

                case "parameter":
                    AresParamInterface.wf_element_handler(
                        wf_element_value=wf_element_value,
                        input_hash_lists=tmp_param_hash_lists,
                        output_dir=output_dir,
                        meta_data=meta_data,
                    )

                case "plugin" | "sim_unit" | "merge":
                    plugin_input: SimUnitElement | PluginElement | MergeElement = (
                        wf_element_value.model_copy()
                    )

                    if isinstance(plugin_input, SimUnitElement):
                        plugin_input.plugin_path = (
                            Path(__file__).parent.parent
                            / "plugins"
                            / "simunit"
                            / "simunit.py"
                        )
                        plugin_input.source_priority = list(
                            reversed(wf_element_value.element_workflow)
                        )
                    elif isinstance(plugin_input, MergeElement):
                        plugin_input.plugin_path = (
                            Path(__file__).parent.parent
                            / "plugins"
                            / "merge"
                            / "merge.py"
                        )
                    else:
                        plugin_input.plugin_path = plugin_input.file_path

                    # filtering relevant parameter for plugin element
                    plugin_input.parameter_obj = [
                        [
                            param_storage[hash]
                            for hash in hash_lists
                            if hash in param_storage
                        ]
                        for hash_lists in tmp_param_hash_lists
                    ]
                    plugin_input.hash_lists_parameter = tmp_param_hash_lists

                    # filtering relevant data for plugin element
                    plugin_input.data_obj = [
                        [
                            data_storage[hash]
                            for hash in hash_lists
                            if hash in data_storage
                        ]
                        for hash_lists in tmp_data_hash_lists
                    ]
                    plugin_input.hash_lists_data = tmp_data_hash_lists

                    plugin_input.output_dir = output_dir

                    AresPluginInterface(
                        plugin_input=plugin_input,
                    )

            # update workflow element hash list and clear temporary hash list for next iteration
            for hash_key in AresParamInterface.tmp_hash_lists:
                wf_element_value.hash_lists_parameter[hash_key] = param_storage[
                    hash_key
                ].dependencies
            for hash_key in AresDataInterface.tmp_hash_lists:
                wf_element_value.hash_lists_data[hash_key] = data_storage[
                    hash_key
                ].dependencies

            AresParamInterface.tmp_hash_lists = []
            AresDataInterface.tmp_hash_lists = []
            workflow_progress.advance()

    # TODO: if parameter/measurement not needed anymore => drop it
    ares_wf.save(output_dir=output_dir)
    logger.info("ARES pipeline successfully finished.")
    logger.info(f"Log files were saved to: {logger.log_dir.resolve()}")
    logger.info(f"ARES cache directory: {ares_cache_dir().resolve()}")
