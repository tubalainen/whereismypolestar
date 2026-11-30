---
name: backlog
description: Turn a plan, idea or feature description into well-scoped GitHub issues. Use when the user types /backlog or asks in plain language to plan work or create issues, e.g. "create issues for this", "break this down into tasks", "plan the next version", "skapa issues för det här", "bryt ner det i uppgifter".
---

# Backlog: from plan to issues

Do not write code.

1. **Understand.** Read the plan, CLAUDE.md and the relevant code. Check open issues to
   avoid duplicates: `gh issue list --state open --limit 100`.
2. **Break down.** One issue = one PR, ideally under ~400 changed lines. Note the order
   where it matters ("depends on #x").
3. **Propose.** Show a numbered list: Conventional-Commit title (e.g. `feat: add login
   form`), one-line goal, dependencies. Wait for the user's approval or edits.
4. **Create** each approved issue with the structure of `.github/ISSUE_TEMPLATE/issue.md`:
   `gh issue create --title "<title>" --body-file <body>`
5. **Report** the issue numbers and links, and which to start first with `/task <n>`.
