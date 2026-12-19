# AGENTS.md

## Coding conventions

Path-scoped conventions live in `.github/instructions/`. Read the relevant file
before editing matching files:

- Python (`**/*.py`): `.github/instructions/coding-python.instructions.md`
- Unit tests (`test/**/*.py`):
  `.github/instructions/testing-unit.instructions.md`
- Example tests (`test/examples/**/*.py`):
  `.github/instructions/testing-examples.instructions.md`
- Markdown (`**/*.md`): `.github/instructions/markdown.instructions.md`

## Test

For a fast feedback loop, run only the affected tests first, e.g.
`pytest ./test/<path/to/test>.py`. See
`.github/instructions/testing-unit.instructions.md` for the canonical full-suite
and coverage commands.
