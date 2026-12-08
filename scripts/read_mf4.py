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

from typing import Sequence

from asammdf import MDF

mf4_paths: Sequence[str] = [
    # "/home/andrae/Dokumente/10_git/ares/examples/data/data_example_1.mf4",
    # "/home/andrae/Dokumente/10_git/ares/examples/data/data_example_2.mf4",
    "/home/andrae/Dokumente/10_git/ares/examples/data/data_example_3.mf4",
    "/home/andrae/Dokumente/10_git/ares/examples/output/data_3_5c64fdea_20260117190255.mf4",
]

all_data_dict: dict[str, dict[str, object]] = {}


for mf4_path in mf4_paths:
    data_dict: dict[str, object] = {}
    with MDF(mf4_path) as mdf:
        for group_index, group in enumerate(mdf.groups):
            for channel in group["channels"]:
                channel_name = channel.name
                key = f"group{group_index}:{channel_name}"
                try:
                    values = mdf.get(channel_name, group=group_index).samples
                    data_dict[key] = values
                except Exception as e:
                    print(
                        f"Warnung: {channel_name} in group {group_index} konnte nicht gelesen werden: {e}"
                    )
    all_data_dict[mf4_path] = data_dict

for path, channels in all_data_dict.items():
    print(f"{path}: {list(channels.keys())}")
