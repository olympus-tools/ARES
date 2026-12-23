# Contributing to ARES

Thank you for your interest in contributing to ARES! We welcome contributions of all kinds, including bug reports, feature requests, and code improvements.

Before you begin, please read our [Code of Conduct](CODE_OF_CONDUCT.md) to ensure a welcoming and inclusive environment for everyone.

## Table of Contents

* [1. Getting Started](#1-getting-started)
    * [1.1 Development Setup](#11-development-setup)
    * [1.2 Running Tests](#12-running-tests)
* [2. How to Contribute](#2-how-to-contribute)
    * [2.1 Bug Reports & Feature Requests](#21-bug-reports--feature-requests)
    * [2.2 Code Contributions](#22-code-contributions)
    * [2.3 Documentation](#23-documentation)
* [3. Understanding the Codebase](#3-understanding-the-codebase)
    * [3.1 Quick Architecture Overview](#31-quick-architecture-overview)
    * [3.2 Where to Make Changes?](#32-where-to-make-changes)
* [4. License Agreement](#4-license-agreement)
* [5. Getting Help](#5-getting-help)

---

**⚠️ NOTE:** Linux is highly recommended for contributing to ARES, as the launch.json and make commands are designed Linux.

## 1. Getting Started

### 1.1 Development Setup

To set up your development environment:

1. **Clone the repository:**
   ```bash
   git clone https://github.com/olympus-tools/ARES.git
   cd ares
   ```

2. **Set up a Python virtual environment:**
   ```bash
   make setup-venv
   ```
   This command creates a virtual environment in `.venv/` and installs all required dependencies from `pyproject.toml`.

3. **Activate the virtual environment:**
   ```bash
   source .venv/bin/activate  # Linux/macOS
   # or
   .venv\Scripts\activate     # Windows
   ```

4. **Verify the installation:**
   ```bash
   python -m ares --version
   ```

5. **VSCode Debugging (optional):**
   If you use Visual Studio Code, launch configurations for debugging the examples are already set up in `.vscode/launch.json`. You can use these to debug ARES workflows directly from the IDE.

### 1.2 Running Tests

Create or sync the virtual environment with `make setup-venv`, then activate it
(see above). Before submitting your changes, ensure all tests pass:

```bash
# Run all tests
make test-requirements
# alternatively, when .venv is activated: pytest
# alternatively, without activating .venv: uv run pytest

# Run a specific test file (activated .venv)
pytest test/utils/test_logger.py
# Run a specific test file without activation
uv run pytest test/utils/test_logger.py

# Run tests with coverage report
make test-coverage

# Run workflow example tests (excluded from the default run)
make test-examples
```

Coverage is configured in `.coveragerc` with branch coverage for `ares` and a
minimum total coverage (`fail_under = 77`). See [AGENTS.md](AGENTS.md#testing)
for the full testing conventions.

**Where to place tests:**
- Unit tests go in `test/` directory, mirroring the structure of `ares/`
- Example: Tests for `ares/utils/logger.py` → `test/utils/test_logger.py`
- Integration tests for examples → `test/examples/` (excluded by default;
  run with `make test-examples`)

**Test requirements:**
- All new features must include tests
- Bug fixes should include a test that catches the bug
- Keep overall coverage stable or improving; aim for high coverage on
  critical code paths

---

## 2. How to Contribute

We encourage you to submit pull requests to fix bugs, add new features, or improve documentation.

### 2.1 Bug Reports & Feature Requests

Before you start coding, please create a new issue for your planned work. This helps us track the problem and coordinate contributions.

* For **Bug Reports**, please use our [Bug Report Template](https://github.com/olympus-tools/ARES/issues/new?template=bug_report.md).
* For **Feature Requests**, please use our [Feature Request Template](https://github.com/olympus-tools/ARES/issues/new?template=feature_request.md).

### 2.2 Code Contributions

**Before submitting a pull request:**

1.  **Fork the repository** and create a new branch from `master`. The branch name should be linked to your issue (e.g., `fix-issue-123` or `feature-124`).
2.  **Make your changes.** Ensure your code is well-commented and follows the conventions in [AGENTS.md](AGENTS.md) and the [Python license header](#python-license-header).
3.  **Format your code** using `make format`. Verify formatting compliance with `make format-check` before committing.
4.  **Test your changes.** Verify that your code works as expected and doesn't introduce any new bugs.
5.  **Check third-party licenses.** If you added or modified runtime dependencies in `pyproject.toml`, run:
    ```bash
    make thirdpartycheck
    ```
    This checks the runtime dependencies in the locked environment against an
    allowlist of permissive licenses and fails on GPL, LGPL, AGPL, and SSPL
    licenses. CI runs the same check on Linux. The policy and the reviewed exceptions are
    defined in `[tool.pip-licenses]` in `pyproject.toml`; add an exception to
    `ignore-packages` only after reviewing the license and document the reason
    there. `make release` creates
    `THIRD_PARTY_LICENSES.txt` (`make release-licenses`) for the release archive.
6.  **Sign your commits.** All commits must be signed using GPG or SSH keys to verify authorship. See [GitHub's guide on commit signing](https://docs.github.com/en/authentication/managing-commit-signature-verification/signing-commits) for setup instructions.
7.  **Write clear and structured commit messages.** We use the [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/) specification.

**In your pull request, please:**

* Reference the related issue by number (e.g., `Closes #123`).
* Provide a detailed description of your changes.
* Explain the motivation behind the change.
* Add at least one required PR label: `documentation`, `feature`, `bugfix`,
  or `test`.

### 2.3 Documentation

Improving our documentation is a great way to contribute, especially if you're new to the project. You can help by:

* Correcting typos and grammatical errors.
* Improving the clarity of existing documentation.
* Adding new examples or tutorials.

---

## 3. Understanding the Codebase

Before diving into code contributions, we recommend familiarizing yourself with the ARES architecture:

📖 **[Architecture Documentation](architecture.md)** - Comprehensive technical documentation covering:
- System architecture with layer diagrams
- Class structures for all major components
- Design patterns (Flyweight, Factory, Strategy)
- Key design decisions and rationale

### 3.1 Quick Architecture Overview

ARES is organized in four main layers:

1. **Orchestration Layer** (`ares/core/`) - Pipeline and workflow execution
2. **Plugin Layer** (`ares/plugins/`) - Extensible processing units (SimUnit, custom plugins)
3. **Interface Layer** (`ares/interface/`) - File I/O handlers with caching (MF4, DCM, JSON)
4. **Base Types** (`ares/interface/`) - Core data structures (Signal, Parameter)

### 3.2 Where to Make Changes?

- **Adding a new file format?** → Implement a handler in `ares/interface/data/` or `ares/interface/parameter/`
- **Creating a custom plugin?** → See `ares/plugins/simunit/simunit.py` as reference
- **Modifying workflow logic?** → Check `ares/core/pipeline.py` and `ares/core/workflow.py`
- **Adding new base types?** → Extend `ares/interface/data/signal.py` or `ares/interface/parameter/ares_parameter.py`

---

## 4. License Agreement

By contributing to ARES, you agree that your contributions will be licensed under the **Apache License 2.0**.

Your submissions are understood to be under the same [Apache 2.0 License](LICENSE) that covers the project.

For more details, see the [License section in the README](README.md#7-license).

### Python license header

Every Python file except `__init__.py` must start with the following license
header docstring:

```python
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
```

### Third-party license obligations at release

`make thirdpartycheck` only reads package metadata. It does not replace a review of the shipped executables and is not legal advice. Before each release:

- **asammdf (LGPL-3.0-or-later):** Keep it unmodified and keep its license text in `THIRD_PARTY_LICENSES.txt`. Verify that recipients can replace it in the one-file executable and can obtain its [source](https://github.com/danielhrisca/asammdf).
- **SciPy:** Linux wheels bundle OpenBLAS, LAPACK, libgfortran (GPL-3.0-or-later with GCC runtime exception) and libquadmath (LGPL-2.1-or-later). Windows wheels can differ, and `THIRD_PARTY_LICENSES.txt` is generated from the Linux environment only.
- **Bundled system libraries:** Inspect the PyInstaller archive of each executable (`pyi-archive_viewer`) for libraries such as `libreadline` (GPL). `make build-executable` already fails if `readline` is included.
- **Dev-only packages** (e.g. matplotlib, pytest) are not part of the executable. `make build-executable` uses a separate environment (`.venv-executable`) with the runtime dependencies and PyInstaller only, and fails if one of the packages in `BUILD_PACKAGES` is included.

---

## 5. Getting Help

If you need help or have questions about contributing:

* **GitHub Issues:** For bug reports, feature requests, or technical questions, create an [issue](https://github.com/olympus-tools/ARES/issues)
* **Support Requests:** Use our [Support Request Template](https://github.com/olympus-tools/ARES/issues/new?template=support_request.md)
* **Pull Request Discussions:** Ask questions directly in your PR

**Review Process:**
- Pull requests are typically reviewed within 1-2 weeks
- Maintainers may request changes or ask clarifying questions
- Once approved, your PR will be merged into the main branch

---

Thank you for your valuable contribution!
