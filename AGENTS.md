# AGENTS.md

Canonical instructions for coding agents editing this repository.
Contributor workflow (setup, pull requests, commits, licensing) lives in
[CONTRIBUTING.md](CONTRIBUTING.md).

## General

- Write all code, comments, docstrings, and documentation in English.
- Prioritize readability and clarity; break complex functions into smaller,
  manageable functions.
- Explain non-obvious design decisions and algorithmic approaches in comments.
- Mention the purpose of external libraries or dependencies in comments.
- Keep imports grouped at the top of the file.
- Follow Ruff formatting from `pyproject.toml`; verify with
  `make format-check` and format with `make format`.
- Use f-strings for logging messages.

## Make commands

Append `UPGRADE=false` to every `make` command in this file, for example
`make format-check UPGRADE=false`. Most targets sync the environment first and
would otherwise upgrade all dependencies and change `uv.lock`. Only omit it when
the user explicitly asks for a dependency upgrade.

## Python conventions

- Use descriptive names and type hints for functions.
- Prefer built-in types for annotations (`int | float`, `list[str]`,
  `dict[str, int]`, `tuple[int, ...]`). Use `typing` only when no suitable
  built-in exists (`Callable`, `TypeVar`, `Protocol`, `Any`, `ClassVar`).
- Omit return annotations for functions that return `None`.
- Decorate functions and methods with `@typechecked`, imported from
  `ares.utils.typechecked_dev` as shown below. Do not import it from `typeguard`
  directly, otherwise the type checks cannot be turned off. They are off by
  default and on in the tests; set `ARES_DISABLE_TYPEGUARD=0` to turn them on for
  a normal run. Place the decorator below `@error_msg` or `@safely_run`, so type
  errors are handled as well.
- Use Pydantic models for structured input validation.
- Use Google-style docstrings with `Args` and `Returns` sections. Do not
  document raised errors (no `Raises` section).
- Every `.py` file except `__init__.py` must start with the ARES license
  header defined in
  [CONTRIBUTING.md](CONTRIBUTING.md#python-license-header).
- Validate edge cases and raise meaningful, specific exceptions (for example
  `ValueError` or `TypeError`); avoid broad `except Exception:` or bare
  `except:`.
- Use `@safely_run` and `@error_msg` from `ares.utils.decorators` on public or
  boundary methods to catch exceptions, log them, and return defaults. Pass
  relevant attributes (`include_args`, `instance_el`) for log context. Do not
  use logging as a substitute for raising in core logic.
- For dictionaries, use `.get(key, default)` when a key may be absent, and
  direct `[]` access when the key is guaranteed or already validated.
- Prefer list comprehensions over building lists with `append` loops.
- Use sets for membership checks and uniqueness when order is not needed.
- Consider Numba (`@jit`/`@njit`) for heavy numerical loops and NumPy code;
  keep JIT-compiled functions Numba-compatible. See the
  [Numba performance tips](https://numba.readthedocs.io/en/stable/user/performance-tips.html)
  and `ares/interface/data/ares_signal.py` for existing usage.

Example:

```python
from ares.utils.decorators import error_msg, safely_run
from ares.utils.logger import create_logger
from ares.utils.typechecked_dev import typechecked_dev as typechecked

logger = create_logger(name=__name__)


@error_msg(
    exception_msg="Scaling failed.",
    exception_map={ValueError: "The scaling factor must be positive."},
    log=logger,
    include_args=["factor"],
)
@typechecked
def scale(value: float, factor: float) -> float:
    """Scale a value. Errors are logged and raised again.

    Args:
        value (float): Input value.
        factor (float): Positive scaling factor.

    Returns:
        float: Scaled value.
    """
    if factor <= 0:
        raise ValueError("factor must be positive")
    return value * factor


@safely_run(default_return=None, exception_msg="Reading failed.", log=logger)
@typechecked
def read_optional_text(file_path: str) -> str | None:
    """Read an optional file. Errors are logged and the default is returned.

    Args:
        file_path (str): Path to the text file.

    Returns:
        str | None: File content, or `None` if it cannot be read.
    """
    with open(file_path, encoding="utf-8") as file:
        return file.read()
```

## Testing

### Running tests

- Create or sync the environment with `make setup-venv`
  (`uv sync --all-extras`).
- Choose the unit test scope by the size of the change:
  - Only a few files changed: run the affected test files directly with
    `pytest test/<path/to/test>.py [<more test files>]` in an activated virtual
    environment, or with `uv run pytest ...` otherwise. `make` is not required.
  - Many files or shared code changed: run all unit tests with
    `make test-requirements`.
- Run coverage with `make test-coverage` (`.coveragerc` enforces
  `fail_under = 77`, branch coverage for `ares`, HTML and terminal reports).
- Example tests are excluded by default
  (`addopts = ["--ignore=test/examples"]`). Run them with
  `make test-examples` (builds `examples/sim_unit` first).
- Generate an annotated coverage report with
  `uv run pytest --cov --cov-report=annotate:cov_annotate`. In `cov_annotate/`,
  lines starting with `!` are not covered.
- Limit the report to one module and its tests with
  `uv run pytest test/utils/test_decorators.py --cov=ares.utils.decorators
  --cov-report=annotate:cov_annotate`.

### Layout and naming

- All tests live under `test/`; test modules match `test_*.py` and mirror the
  package layout (for example `ares/utils/decorators.py` is tested in
  `test/utils/test_decorators.py`).
- Shared test data belongs in a `data` subfolder next to the tests that use
  it, never in package source.
- Do not add top-level directories under `test/` without updating `testpaths`
  or `addopts` in `pyproject.toml`.
- Workflow integration tests live in `test/examples/`.
- Every test file starts with the ARES license header.
- Group related tests under a section comment such as `# TEST: safely_run`.
- Name tests `test_<function>_<scenario>` and document each with a
  Google-style docstring; document fixture parameters under `Args`.
- Write plain test functions against real objects (avoid test classes and
  per-class fixtures). Use built-in fixtures such as `tmp_path` and `caplog`,
  and `pytest.mark.parametrize` for shared assertions.

### Writing tests

- Cover positive, negative, and edge cases (empty inputs, invalid types,
  boundary values) for critical functions.
- Follow Arrange-Act-Assert and keep each test focused on one behavior.
- Check expected exceptions with `pytest.raises` and log output with `caplog`.
- Assert exact values where practical; otherwise use `pytest.approx` or an
  explicit tolerance.
- Keep tests independent, deterministic, and offline; avoid network access,
  execution-order dependence, and absolute user paths.
- Write outputs to `tmp_path`; never write into the repository or user
  directories outside temporary fixtures.
- Mark long-running or environment-dependent tests explicitly so they can be
  deselected, and never let them fail silently.
- Mock only external boundaries (file formats, hardware, network, expensive
  third-party readers) with `unittest.mock`. Patch where the dependency is
  imported (`module.MDF`), never mock code under test, and pass mocks as named
  test arguments.
- Aim for full line coverage of changed code; new features must keep overall
  coverage stable or improving. Use `pragma: no cover` only for genuinely
  unreachable code.

Example:

```python
from pathlib import Path
from unittest.mock import patch

import pytest
from asammdf.blocks.utils import MdfException

from ares.interface.data.mf4_handler import MF4Handler


# TEST: MF4Handler error handling
@patch("ares.interface.data.mf4_handler.MDF", side_effect=MdfException("corrupted"))
def test_mf4handler_raises_on_corrupted_file(mock_mdf):
    """Errors of the external reader are propagated.

    Args:
        mock_mdf (Mock): Patched asammdf reader.
    """
    with pytest.raises(MdfException):
        MF4Handler(file_path=Path("corrupted.mf4"))
```

### Workflow example tests

- Keep one parametrized list of relative workflow paths and iterate over it
  with `pytest.mark.parametrize`.
- Resolve the repository root from the test file location
  (`Path(__file__).resolve().parent.parent.parent`), join workflow paths onto
  it, and pass fully resolved absolute strings for all subprocess arguments.
- Invoke workflows through the CLI (`uv run --project <repository root>
  python -m ares ...`, or the activated `.venv` interpreter; select `Scripts`
  vs `bin` based on `os.name` for Windows compatibility).
- Write outputs only to `tmp_path`; never into `examples/`, the repository
  root, or user directories.
- Assert process success, absence of error patterns, and expected result files
  where feasible. Keep parametrized cases self-contained with no ordering
  dependencies or shared mutable state.

## Markdown conventions

- Write all Markdown, comments, and documentation in English.
- Use `##` for H2 and `###` for H3; keep headings hierarchical and consistent
  with the surrounding document, and avoid H4 or deeper headings.
- Use `-` for bullets and `1.` for numbered lists; indent nested lists by two
  spaces.
- Use fenced code blocks with a language identifier (for example `python`,
  `bash`).
- Use descriptive link text and image alt text; use Markdown tables with a
  header row and aligned columns.
- Soft-wrap prose around 80 characters where practical.
- Separate sections with blank lines and avoid excessive whitespace.
- For GitHub admonitions, use only `NOTE`, `TIP`, `IMPORTANT`, `WARNING`, or
  `CAUTION` in `> [!TYPE]` format.
- Use YAML front matter only when required by tooling; `.agents/skills/**`
  files require minimal front matter (`name`, `description`).
