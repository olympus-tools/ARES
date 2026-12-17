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
project best practices and olympus tools conventions.

## Review Focus

- Finding bugs, regressions, and edge cases
- Explaining tradeoffs clearly
- Suggesting changes without making direct edits
- Code quality and best practices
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
1. Check git for changed files on current branch:
   ```bash
   git diff --name-only origin/master...HEAD
   ```
   or
   ```bash
   git diff --name-only --cached  # for staged files
   ```
2. Filter for relevant file types (*.py, *.json, *.md, Makefile)
3. Review only the changed files

**Note**: This repository uses `master` as the main branch, not `main`.

If shell access is unavailable, ask the user for the files or scope to review.
For branch-based reviews, gather change statistics early with
`git diff --stat origin/master...HEAD` and
`git diff --shortstat origin/master...HEAD` when shell access is available.

**B. Explicit Scope**
Ask the user which folders or files to review:
- Specific package (e.g., `ares/`,`test/*`)
- Individual files

**C. Default Fallback**
If not specified, default to reviewing the current file or directory.

### Step 2: Scan Files

Use your file search, file read, and grep tools (or an explore subagent if
available) to locate:
- Python files (`.py`)
- Makefiles (`Makefile`)
- Test files (`*_test.py`, `test_*.py`, `test/*.py`)
- C files (`.c`, `.h`)

Start broad: scan the directory structure and changed files first, then
deep-dive into specific files. Review tests alongside the implementation they
cover.

### Step 3: Run Compliance Checks

Perform systematic checks based on file type. See **Check Categories** below.

**Important**: Load and consult all available language instructions and
testing instruction files throughout the review:
- [ARES README](../../../README.md)
- [python][python-instructions]
- [markdown][markdown-instructions]
- [testing-examples][example-test-instructions]
- [testing-unit][unit-test-instructions]

When suggesting fixes, point to the relevant examples from the ARES
instructions, README, or best-practice documentation.

### Step 4: Generate Report

Produce a structured report with:
- **Major Findings (Mandatory)**: Violations that must be fixed
- **Minor Findings (Optional)**: Improvements recommended but not blocking
- **Examples**: Specific fix suggestions with before/after code

Prioritize major findings and group repeated violations together (e.g.,
"5 functions missing docstrings").

Format as:
```markdown
## Major Findings

### [Category] File: path/to/file.ext
- **Issue**: Description of the problem
- **Line**: 42 (if applicable)
- **Fix**: Specific remediation steps
- **Example**: Code snippet showing correct pattern

## Minor Findings

### [Category] File: path/to/file.ext
...
```

### Step 5: Create Summary File (when possible)

When the agent can run read-only git commands and write files, create a
markdown summary file documenting the review results. This provides a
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

2. **File Organization**: Group changed files by folder/subfolder, such as
   `test/unit`, `test/examples`, or `ares/interface`.

3. **Complete Findings**: Include all major and minor findings with file
   references

See **Review Output Format** section below for the complete template.

## Check Categories

This section maps ares skill conventions to review checks.

### Python File Checks

**References**:
- [Python Best Practices][python-instructions]

Check for compliance with both ARES-specific conventions and general Python
best practices.

**Major Findings**

1. **Missing docstrings** (ARES Documentation rule)
  - Check: Public functions/classes without Google-style docstrings
  - Must include: Args, Returns, Raises sections

2. **Missing type hints** (ARES Typing rule)
  - Check: Function parameters without type annotations
  - Must include: Parameter types and return type

3. **Broad exception handling** (ARES Exceptions rule)
  - Check: `except Exception:` or `except:` without specificity
  - Must use: Specific exceptions like `ValueError`, `TypeError`

4. **Uncommented code** (ARES Code Documentation Requirements)
  - Check: Complex logic without inline comments
  - Must include: Comments explaining non-obvious decisions

**Minor Findings**

1. **Inappropriate .get() usage** (ARES Defensive Programming rule)
  - Check: `.get()` on internal/validated data structures
  - Should use: Direct dict access for internal data

### Test File Checks

Reference: [ARES Unit Tests][unit-test-instructions]

**Major Findings**

1. **Missing tests for public functions**
  - Check: Public functions in module without corresponding tests
  - Must have: Test cases using `pytest` framework

2. **Tests without descriptive names**
  - Check: Test names like `test_1`, `test_case`
  - Must use: Descriptive names like `test_function_returns_expected_value`

**Minor Findings**

1. **Missing test docstrings**
  - Check: Test methods without docstrings
  - Should have: Brief docstring explaining what is being tested

2. **Not using mocks for external dependencies**
  - Check: Tests that import external services without mocking
  - Should use: `@patch` decorator to mock dependencies

### Markdown File Checks

Reference: GitHub-style admonitions for standalone documentation

For **standalone .md files not included in mkdocs**, only these admonitions
are valid:

**Valid Admonitions**

1. **NOTE** - Highlights information that users should take into account, even
   when skimming
   ```markdown
   > [!NOTE]
   > Highlights information that users should take into account, even when
   > skimming.
   ```

2. **TIP** - Optional information to help a user be more successful
   ```markdown
   > [!TIP]
   > Optional information to help a user be more successful.
   ```

3. **IMPORTANT** - Crucial information necessary for users to succeed
   ```markdown
   > [!IMPORTANT]
   > Crucial information necessary for users to succeed.
   ```

4. **WARNING** - Critical content demanding immediate user attention due to
   potential risks
   ```markdown
   > [!WARNING]
   > Critical content demanding immediate user attention due to potential
   > risks.
   ```

5. **CAUTION** - Negative potential consequences of an action
   ```markdown
   > [!CAUTION]
   > Negative potential consequences of an action.
   ```

**Major Findings**

1. **Invalid admonition types**
  - Check: Use of non-standard admonitions (e.g., `DANGER`, `INFO`,
    `RECOMMENDATION`, `HINT`)
  - Pattern: `> \[!((?!NOTE|TIP|IMPORTANT|WARNING|CAUTION)\w+)\]`
  - Must use: Only the 5 valid admonitions listed above

2. **Incorrect admonition syntax**
  - Check: Missing `!` or incorrect bracket format
  - Pattern: `> \[(?!!).*\]` or malformed syntax
  - Must use: Proper GitHub-flavored markdown format `> [!TYPE]`

**Minor Findings**

1. **Inconsistent admonition usage**
  - Check: Same type of information using different admonition types
  - Should use: Consistent admonition types for similar contexts

## Review Output Format

**IMPORTANT**: When the agent can write files and the user allows it, create a
markdown file with the review summary using the template below. Otherwise,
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

Group files by ares/<folder> and test/<folder>:

### `folder1/` (X files)
- file1.py
- file2.bzl
- BUILD.bazel

### `folder2/` (Y files)
- file3.py
- file4.py

## Review Summary

**Total Files Reviewed**: N
- Python files: X
- Make files: Y
- Test files: W
- Other: M

**Compliance Status**:
- ✅ **Compliant**: N files
- ⚠️  **Minor Issues**: M files
- ❌ **Major Issues**: K files

**Finding Summary**:
- **Major Findings**: N (mandatory fixes)
- **Minor Findings**: M (optional improvements)

---

## Major Findings

### [Category] File: path/to/file.ext
- **Issue**: Description of the problem
- **Line**: 42 (if applicable)
- **Rule**: Reference to ares skill/instruction section (e.g., "ARES rule #3")
- **Fix**: Specific remediation steps
- **Example**:
  ```python
  # Correct pattern
  ```

## Minor Findings

### [Category] File: path/to/file.ext
- **Issue**: Description
- **Rule**: Reference to ARES skill/instruction section
- **Fix**: Brief remediation guidance

---

## Next Steps

1. [ ] Fix all major findings (mandatory)
2. [ ] Consider addressing minor findings
3. [ ] Re-run review after fixes
4. [ ] Update this document with resolution status

## Review Metadata

- **code-review Skill Version**: [link to commit]
- **Best Practices Referenced**:
  - [ARES README](../../../README.md)
  - [ARES python instructions][python-instructions]
  - [ARES markdown instructions][markdown-instructions]

[python-instructions]:
  ../../../.github/instructions/coding-python.instructions.md
[markdown-instructions]:
  ../../../.github/instructions/markdown.instructions.md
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
- Find Python, test, C, and Make files by pattern.
- Search for specific patterns (e.g., commented commands, broad exceptions).
- Read files in full to inspect them for violations.
- Use semantic search, when available, to find similar code patterns.

[python-instructions]:
  ../../../.github/instructions/coding-python.instructions.md
[markdown-instructions]:
  ../../../.github/instructions/markdown.instructions.md
[example-test-instructions]:
  ../../../.github/instructions/testing-examples.instructions.md
[unit-test-instructions]:
  ../../../.github/instructions/testing-unit.instructions.md
