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

import logging

import pytest

from ares.utils.logger import create_logger


def test_logger_instance():
    """
    Tests if create_logger returns a valid logger instance.
    """
    logger = create_logger("test_logger_instance")
    assert isinstance(logger, logging.Logger)
    assert logger.name == "test_logger_instance"
    assert logger.level == logging.NOTSET


@pytest.mark.parametrize(
    "level, message, expected_in_output",
    [
        (logging.DEBUG, "debug message", True),
        (logging.INFO, "info message", True),
        (logging.WARNING, "warning message", True),
        (logging.ERROR, "error message", True),
        (logging.CRITICAL, "critical message", True),
    ],
)
def test_log_levels_capture(caplog, level, message, expected_in_output):
    """
    Tests that messages are logged correctly at different levels.

    Args:
        caplog: pytest fixture capturing log records.
        level (int): Logging level under test.
        message (str): Message that is logged at the given level.
        expected_in_output (bool): Whether the message must appear in the log.
    """
    caplog.clear()
    logger = create_logger("test_log_levels", level=logging.DEBUG)
    with caplog.at_level(level):
        logger.log(level, message)

    if expected_in_output:
        assert message in caplog.text
    else:
        assert message not in caplog.text


def test_log_level_is_respected(caplog):
    """
    Tests that the logger's level is respected and lower level messages are ignored.

    Args:
        caplog: pytest fixture capturing log records.
    """
    caplog.clear()
    caplog.set_level(logging.WARNING)
    logger = create_logger("test_log_level_respect", level=logging.WARNING)

    # This message should NOT be captured because its level (INFO) is below WARNING
    logger.info("This is an info message.")
    assert "This is an info message." not in caplog.text

    # This message SHOULD be captured
    logger.warning("This is a warning message.")
    assert "This is a warning message." in caplog.text


def test_logfile_defaults_to_ares_cache(monkeypatch, tmp_path):
    """
    Tests that log files are written below the ARES cache directory when no
    log directory is given.

    Args:
        monkeypatch: pytest fixture to set environment variables.
        tmp_path (Path): pytest fixture providing a temporary directory.
    """
    monkeypatch.setenv("ARES_CACHE", str(tmp_path))
    log_name = "ares.test_logfile_defaults_to_ares_cache"
    logger = create_logger(log_name)
    logger.warning("Test message to create the default logfile.")

    assert (tmp_path / "logs" / f"{log_name}.log").exists()


def test_logfile_creation(tmp_path):
    """
    Tests that create_logger writes log files into the requested logdir.

    Args:
        tmp_path (Path): pytest fixture providing a temporary directory.
    """
    log_name = "ares.test_logfile_creation"
    logger = create_logger(log_name, log_dir=tmp_path, level=logging.INFO)
    logger.setLevel(logging.INFO)
    logger.info(
        "This is a test message to create the corresponding logfile for testing."
    )
    logfile = tmp_path / "ares_logs" / f"{log_name}.log"
    assert logfile.exists()
