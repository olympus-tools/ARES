---
name: code-review
description: >-
  Review code for bugs, regressions, and compliance with ARES project
  conventions. Use when: reviewing files or branches, checking Python code
  quality, validating test coverage, auditing code for best practices, or
  pre-merge review.
---

## ARES Code Review

Systematic review of code for bugs, regressions, and compliance with ARES
project conventions.

## Canonical References

Read and apply the project's canonical documentation:

- [AGENTS.md](../../../AGENTS.md): Python, testing, and Markdown conventions.
- [CONTRIBUTING.md](../../../CONTRIBUTING.md): setup, test commands, PR
  process, commits, and the Python license header.

When reporting a finding, cite the relevant `AGENTS.md` or `CONTRIBUTING.md`
section.

## Review Focus

- Finding bugs, regressions, and edge cases
- Explaining tradeoffs clearly
- Suggesting changes without making direct edits
- Compliance with `AGENTS.md` and `CONTRIBUTING.md`
- Performance implications
- Security concerns

## Read-only Review

This skill performs a read-only review:

- Never modify source code, tests, configuration, or documentation.
- Never run commands that change repository state.
- Read-only git commands (`git status`, `git diff`, `git log`,
  `git branch --show-current`) are allowed when a shell is available.
- The only permitted file write is the review summary described in Step 5,
  and only when the agent can write files. If the agent is read-only, present
  the report in chat and state that no summary file was created.

## When to Use

- **Before submitting pull requests** - Review changed files on your branch
- **Pre-commit checks** - Quick scan of staged or modified files
- Checking test coverage and unit test quality

## Review Procedure

### Step 1: Scope the Review

Determine what to review using one of these approaches:

**A. Branch-Based Review (Recommended for PRs)**

1. Check git for changed files on the current branch:
   ```bash
   git diff --name-only origin/master...HEAD
   ```
   or
   ```bash
   git diff --name-only --cached  # for staged files
   ```
2. Filter for relevant file types (`.py`, `.json`, `.md`, `Makefile`, `.c`, `.h`,...)
3. Review only the changed files

**Note**: This repository uses `master` as the main branch, not `main`.

If shell access is unavailable, ask the user for the files or scope to review.
For branch-based reviews, gather change statistics early with
`git diff --stat origin/master...HEAD` and
`git diff --shortstat origin/master...HEAD` when shell access is available.

**B. Explicit Scope**

Ask the user which folders or files to review:

- Specific package (for example `ares/` or `test/*`)
- Individual files

**C. Default Fallback**

If not specified, default to reviewing the current file or directory.

### Step 2: Scan Files

Use your file search, file read, and grep tools (or an explore subagent if
available) to locate:

- Python files (`.py`)
- Makefiles (`Makefile`)
- Test files (`test_*.py`, `test/**/*.py`)
- C files (`.c`, `.h`)
- Markdown files (`.md`)
- Configuration and packaging files (`pyproject.toml`, `.coveragerc`)

Start broad: scan the directory structure and changed files first, then
deep-dive into specific files. Review tests alongside the implementation they
cover.

### Step 3: Apply Canonical Checks

Load both [AGENTS.md](../../../AGENTS.md) and
[CONTRIBUTING.md](../../../CONTRIBUTING.md) and check changed files against
the relevant sections:

- **Python files**: `Python conventions` in `AGENTS.md`, plus the Python
  license header in `CONTRIBUTING.md`.
- **Test files**: `Testing`, `Layout and naming`, `Writing tests`, and
  `Workflow example tests` in `AGENTS.md`.
- **Markdown files**: `Markdown conventions` in `AGENTS.md`.
- **Build, packaging, or dependency changes**: `Code Contributions` in
  `CONTRIBUTING.md`.

When suggesting fixes, point to the relevant section or example in `AGENTS.md`,
`CONTRIBUTING.md`, or existing repository code.

### Step 4: Generate Report

Produce a structured report with:

- **High Findings**: Must be fixed before the merge
- **Medium Findings**: Should be fixed before the merge, exceptions need a reason
- **Low Findings**: Optional improvements, not blocking
- **Examples**: Specific fix suggestions with before/after code

Classify findings as follows:

- **High**:
  - Bugs, regressions, crashes, and security problems
  - Wrong results, especially if the run still reports success
  - Broad exception handling (`except Exception:` or bare `except:`)
  - Bug fixes without a regression test
- **Medium**:
  - Public functions without tests
  - Public functions or classes without a docstring, or without its `Args` and
    `Returns` sections where applicable
  - Missing type hints (functions returning `None` need no return annotation)
  - Complex logic without comments explaining non-obvious decisions
  - External dependencies that are not mocked in unit tests
  - Missing license header in a Python file
- **Low**:
  - Non-descriptive test names such as `test_1` or `test_case`
  - Tests without a docstring
  - `.get()` on keys that are guaranteed or already validated
  - Invalid or inconsistent Markdown admonitions
  - Other deviations from `AGENTS.md` that do not affect behavior

List findings from high to low and group repeated violations together (for
example, "5 functions missing docstrings").

Format as:

```markdown
## High Findings

### [Category] File: path/to/file.ext
- **Issue**: Description of the problem
- **Line**: 42 (if applicable)
- **Rule**: Reference to the relevant `AGENTS.md` or `CONTRIBUTING.md` section
- **Fix**: Specific remediation steps
- **Example**: Code snippet showing the correct pattern

## Medium Findings

### [Category] File: path/to/file.ext
...

## Low Findings

### [Category] File: path/to/file.ext
...
```

### Step 5: Create Summary File (when possible)

When the agent can run read-only git commands and write files, create a
Markdown summary file documenting the review results. This provides a
permanent record for PR reviews and compliance tracking.

If the agent cannot write files (for example, a read-only reviewer
configuration), present the full report in chat instead and note that no
summary file was written.

**File Naming**: `code-review-<branch-name>.md`

**Required Content**:

1. **Change Statistics**: Run git commands to gather metrics:
   ```bash
   git diff --stat origin/master...HEAD
   git diff --shortstat origin/master...HEAD
   ```
2. **File Organization**: Group changed files by actual folder, such as
   `ares/core`, `ares/plugins`, or `test/examples`.
3. **Complete Findings**: Include all high, medium, and low findings with file
   references, using the template below.

## Review Output Format

**IMPORTANT**: When the agent can write files and the user allows it, create a
Markdown file with the review summary using the template below. Otherwise,
present the report in chat.

### Summary File Template

Save the review results to a file named `code-review-<branch-name>.md`:

````markdown
# ARES Compliance Review

**Date**: YYYY-MM-DD
**Reviewer**: AI code reviewer
**Scope**: [branch-based | package | file-based]
**Branch**: [current-branch-name] (if applicable)

## Change Statistics

**Files Changed**: N files
**Lines Added**: +XXX
**Lines Removed**: -YYY

```bash
# Git diff statistics
<output from: git diff --stat origin/master...HEAD>
```

## Files by Folder

Group files by their source and test folders:

### `ares/<folder>/` (X files)
- file1.py
- file2.py

### `test/<folder>/` (Y files)
- test_file1.py
- test_file2.py

## Review Summary

**Total Files Reviewed**: N
- Python files: X
- Make files: Y
- Test files: W
- Other: M

**Compliance Status**:
- ✅ **Compliant**: N files
- 🔴 **High**: H files
- 🟠 **Medium**: M files
- 🟡 **Low**: L files

**Finding Summary**:
- **High Findings**: H (must be fixed)
- **Medium Findings**: M (should be fixed)
- **Low Findings**: L (optional)

---

## High Findings

### [Category] File: path/to/file.ext
- **Issue**: Description of the problem
- **Line**: 42 (if applicable)
- **Rule**: Reference to the relevant section in `AGENTS.md` or
  `CONTRIBUTING.md`
- **Fix**: Specific remediation steps
- **Example**:
  ```python
  # Correct pattern
  ```

## Medium Findings

### [Category] File: path/to/file.ext
- **Issue**: Description of the problem
- **Line**: 42 (if applicable)
- **Rule**: Reference to the relevant section in `AGENTS.md` or
  `CONTRIBUTING.md`
- **Fix**: Specific remediation steps

## Low Findings

### [Category] File: path/to/file.ext
- **Issue**: Description
- **Rule**: Reference to the relevant section in `AGENTS.md` or
  `CONTRIBUTING.md`
- **Fix**: Brief remediation guidance

---

## Next Steps

1. [ ] Fix all high findings
2. [ ] Fix medium findings or give a reason
3. [ ] Consider addressing low findings
4. [ ] Re-run review after fixes
5. [ ] Update this document with resolution status

## Review Metadata

- **code-review Skill Version**: [link to commit]
- **Best Practices Referenced**:
  - [AGENTS.md](../../../AGENTS.md)
  - [CONTRIBUTING.md](../../../CONTRIBUTING.md)
````

## Tools to Use

### Git Commands for Branch Reviews

```bash
# Get files changed on current branch vs master
git diff --name-only origin/master...HEAD

# Get staged files
git diff --name-only --cached

# Get change statistics (for summary file)
git diff --stat origin/master...HEAD
git diff --shortstat origin/master...HEAD

# Get detailed line-by-line statistics per file
git diff --numstat origin/master...HEAD

# Get all changed files including untracked
git status --short

# Get files changed in last N commits
git diff --name-only HEAD~N..HEAD

# Get current branch name
git branch --show-current
```

### File Inspection Tools

Use whatever file read, file search, content search, and semantic search tools
your agent provides:

- Find Python, test, C, Make, and Markdown files by pattern.
- Search for specific patterns (for example commented commands, broad
  exceptions, or missing license headers).
- Read files in full to inspect them for violations.
- Use semantic search, when available, to find similar code patterns.
