# makefile to manage project
# commands:
#   - make setup-venv
#   - make examples
#   - make test-examples
#   - make test-requirements
#   - make sim-interface
#   - make test-coverage
#   - make format
#   - make format-check
#   - make build-executable
#   - make docs
#   - make clean
#   - make release-checklist
#   - make release-changelog
#   - make thirdpartycheck
#   - make release-licenses
#   - make release-upload
#   - make download-release-executables
#   - make release

RELEASE_TAG := $(shell git describe --tags --exact-match --match 'v[0-9]*' 2>/dev/null)
VERSION := $(shell sed -n 's/^version = "\([^"]*\)"/\1/p' pyproject.toml)
RELEASE_ARCHIVE := dist/ares-$(VERSION)-release.zip
UPGRADE ?= true
LOCKED ?= false
REINSTALL_PACKAGE ?=
LICENSE_ENV := .venv-licenses
EXECUTABLE_ENV := .venv-executable
BUILD_PACKAGES := PyInstaller|altgraph|matplotlib|packaging|pytest|_pytest|setuptools|sphinx

# Run targets in order, even with `make -j`. Otherwise `make release` could ask for
# the upload before the checks and builds are finished.
.NOTPARALLEL:

ifeq ($(OS),Windows_NT)
    PLATFORM := windows
    PATHSEP := ;
else
    PLATFORM := unix
    PATHSEP := :
endif

.PHONY: setup-venv
setup-venv:
	echo "Syncing project dependencies:"
	@if [ "$(LOCKED)" = "true" ] || [ "$(LOCKED)" = "TRUE" ] || [ "$(LOCKED)" = "1" ]; then \
		uv sync --all-extras --locked $(if $(REINSTALL_PACKAGE),--reinstall-package $(REINSTALL_PACKAGE),); \
	elif [ "$(UPGRADE)" = "true" ] || [ "$(UPGRADE)" = "TRUE" ] || [ "$(UPGRADE)" = "1" ]; then \
		uv sync --all-extras --upgrade $(if $(REINSTALL_PACKAGE),--reinstall-package $(REINSTALL_PACKAGE),); \
	else \
		uv sync --all-extras $(if $(REINSTALL_PACKAGE),--reinstall-package $(REINSTALL_PACKAGE),); \
	fi

.PHONY: examples
examples: setup-venv
	$(MAKE) -C examples

.PHONY: test-examples
test-examples: setup-venv
	$(MAKE) -C examples/sim_unit all
	uv run pytest test/examples

.PHONY: test-requirements
test-requirements: setup-venv
	uv run pytest

.PHONY: sim-interface
sim-interface: setup-venv
	uv run python -c "from ares.plugins.simunit.sim_interface import SimulationRunner; SimulationRunner.load()"

.PHONY: test-coverage
test-coverage: setup-venv
	NUMBA_DISABLE_JIT=1 uv run pytest --cov --cov-report=html --cov-report=term-missing

.PHONY: format
format: setup-venv
	uv run ruff format .

.PHONY: format-check
format-check: setup-venv
	uv run ruff format --check .

.PHONY: build-executable
build-executable: setup-venv
	@echo "Building executable with PyInstaller..."
	@UV_PROJECT_ENVIRONMENT=$(EXECUTABLE_ENV) uv sync --locked --no-dev --extra executable --quiet
	UV_PROJECT_ENVIRONMENT=$(EXECUTABLE_ENV) uv run --locked --no-sync pyinstaller \
		--onefile \
		--name ares \
		--paths . \
		--paths submodules/dcmi \
		--copy-metadata ares \
		--add-data "ares/plugins/simunit/simunit.py$(PATHSEP)ares/plugins/simunit" \
		--add-data "ares/plugins/simunit/sim_interface.c$(PATHSEP)ares/plugins/simunit" \
		--add-data "ares/plugins/simunit/sim_interface.h$(PATHSEP)ares/plugins/simunit" \
		--add-data "ares/plugins/merge/merge.py$(PATHSEP)ares/plugins/merge" \
		--hidden-import "ares.pydantic_models.datadictionary_model" \
		--hidden-import "ares.plugins.simunit.sim_interface" \
		--hidden-import "ares.plugins.simunit.sim_library" \
		--hidden-import "ares.plugins.simunit.sim_process" \
		--hidden-import "ares.plugins.simunit.simunit" \
		--hidden-import "dcmi" \
		--exclude-module "readline" \
		--exclude-module "setuptools" \
		--exclude-module "packaging" \
		ares/__main__.py
	@contents="$$(uv run --locked --no-sync pyi-archive_viewer -b "dist/ares$(if $(filter windows,$(PLATFORM)),.exe,)")" || { echo "Error: could not inspect the executable archive." >&2; exit 1; }; \
	if printf '%s\n' "$$contents" | grep -iq 'readline'; then \
		echo "Error: executable contains readline; review its license before distribution." >&2; exit 1; \
	fi
	@modules="$$(uv run --locked --no-sync pyi-archive_viewer -b -r "dist/ares$(if $(filter windows,$(PLATFORM)),.exe,)")" || { echo "Error: could not inspect the executable archive." >&2; exit 1; }; \
	if printf '%s\n' "$$modules" | grep -E '^ *($(BUILD_PACKAGES))([./[:space:]]|$$)'; then \
		echo "Error: executable contains packages that are not runtime dependencies." >&2; exit 1; \
	fi
	@echo ""
	@echo "Executable created in dist/ares"

.PHONY: build-package
build-package: setup-venv
	@echo "Building Python packages..."
	uv build
	uv run twine check dist/*.whl dist/*.tar.gz

.PHONY: release-checklist
release-checklist:
	@echo "ARES Release Checklist:"
	@test -n "$(VERSION)" || (echo "Error: no version found in pyproject.toml."; exit 1)
	@test "$(RELEASE_TAG)" = "v$(VERSION)" || (echo "Error: current commit must have tag v$(VERSION)."; exit 1)
	@test -z "$$(git status --porcelain)" || (echo "Error: working tree must be clean."; git status --short; exit 1)
	@grep -q '^## \[$(VERSION)\]' CHANGELOG.md || (echo "Error: CHANGELOG.md has no section for $(VERSION)."; exit 1)
	@echo "Release $(VERSION) is tagged on the current commit."

.PHONY: release-changelog
release-changelog:
	@test -n "$(VERSION)" || (echo "Error: run this target on a tagged commit."; exit 1)
	@grep -q '^## \[$(VERSION)\]' CHANGELOG.md || (echo "Error: add ## [$(VERSION)] to CHANGELOG.md before releasing."; exit 1)
	@echo "CHANGELOG.md contains release $(VERSION)."

.PHONY: thirdpartycheck
thirdpartycheck: UPGRADE=false
thirdpartycheck: LOCKED=true
thirdpartycheck: setup-venv
	@echo ""
	@echo "Checking licenses of runtime dependencies..."
	@UV_PROJECT_ENVIRONMENT=$(LICENSE_ENV) uv sync --locked --no-dev --quiet
	@uv run --locked --no-sync pip-licenses --python $(LICENSE_ENV)/bin/python --format=plain
	@echo "Third-party license check complete."

.PHONY: release-licenses
release-licenses: thirdpartycheck
	@mkdir -p dist
	@cd dist && uv run --project .. --locked --no-sync pip-licenses \
		--python ../$(LICENSE_ENV)/bin/python --ignore-packages ares \
		--with-license-files --with-notice-files --no-license-path \
		--format=plain-vertical \
		--output-file THIRD_PARTY_LICENSES.txt
	@echo "Created dist/THIRD_PARTY_LICENSES.txt."

.PHONY: release-upload
release-upload:
	@echo ""
	@printf "Upload Python packages to TestPyPI, PyPI, or skip? [test/pypi/skip] "; \
	read -r REPO; \
	if [ "$$REPO" = "test" ]; then \
		uv run twine upload --repository testpypi dist/*.whl dist/*.tar.gz; \
	elif [ "$$REPO" = "pypi" ]; then \
		uv run twine upload dist/*.whl dist/*.tar.gz; \
	elif [ "$$REPO" = "skip" ]; then \
		echo "Upload skipped."; \
	else \
		echo "Invalid choice. Aborting."; exit 1; \
	fi

.PHONY: release
release: release-checklist release-changelog release-licenses docs build-package release-artefacts release-upload
	@echo ""
	@echo "Release process complete!"

.PHONY: download-release-executables
download-release-executables: release-checklist
	@echo "Downloading Windows and Linux executables for v$(VERSION)..."
	uv run python scripts/download_release_executables.py --version "$(VERSION)"

.PHONY: release-artefacts
release-artefacts: docs download-release-executables
	@echo "Creating release archive $(RELEASE_ARCHIVE)..."
	uv run python scripts/create_release_archive.py --version "$(VERSION)" --docs-dir docs/sphinx/_build/html

.PHONY: docs
docs: setup-venv
	uv run sphinx-build -M html docs/sphinx docs/sphinx/_build
	@echo ""
	@echo "Open docs/sphinx/_build/html/index.html in your browser."

.PHONY: clean
clean:
	uv run python scripts/clean.py
