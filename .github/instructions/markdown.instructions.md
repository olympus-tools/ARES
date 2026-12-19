---
description: 'Documentation and content creation standards'
applyTo: '**/*.md'
---

## Markdown Content Rules

All Markdown content, comments, and documentation must always be written in
English.

1. **Headings**: Use `##` for H2 and `###` for H3. Keep headings hierarchical
   and consistent with the surrounding document. Avoid H4 and deeper headings;
   restructure the content instead.
2. **Lists**: Use `-` for bullet points and `1.` for numbered lists. Indent
   nested lists with two spaces and keep spacing consistent.
3. **Code Blocks**: Use fenced code blocks with triple backticks and specify
   the language for syntax highlighting (e.g. `python`, `bash`).
4. **Links**: Use `[link text](URL)` with descriptive link text and valid URLs.
5. **Images**: Use `![alt text](image URL)` and include a brief description of
   the image in the alt text.
6. **Tables**: Use Markdown tables with a header row and aligned columns.
7. **Line Length**: Soft-wrap prose around 80 characters for readability.
8. **Whitespace**: Separate sections with blank lines and avoid excessive
   whitespace.

## Front Matter

Internal tooling documents such as `.github/instructions/*.md` and
`.agents/skills/**` use minimal YAML front matter (e.g. `description`,
`applyTo`). Other repository Markdown files do not require front matter unless
they are consumed by a tool that needs it.
