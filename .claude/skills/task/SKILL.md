---
name: task
description: Solve one GitHub issue end-to-end and open a pull request. Use when the user types /task <number> or asks in plain language to work on an issue, e.g. "work on issue 12", "fix #12", "take #7", "jobba på issue 12", "lös #12".
---

# Task: solve issue #<n>

Follow `.claude/rules/workflow.md`.

## 1. Read the issue

`gh issue view <n> --comments`. If the acceptance criteria are unclear, ask before coding.

## 2. Branch

- In a worktree session (`git rev-parse --show-toplevel` contains `.claude/worktrees/`):
  use the branch you are on.
- Otherwise: check `git status` is clean (if not, stop and ask what to do with the
  changes), then `git fetch origin && git switch -c <type>-<n>-<slug> origin/main`.
- If the project uses the `parallel` add-on, follow `.claude/rules/worktrees.md` instead.

Install dependencies if needed (see CLAUDE.md).

## 3. Implement

- Stay within the issue. Tests follow `.claude/rules/testing.md`:
  - `fix`: first write a regression test that reproduces the bug and watch it fail, then fix
    it and watch it pass.
  - `feat`: add tests for the new behavior.
  - `refactor`: keep the existing tests green without changing them.
- Commit in small steps, Conventional Commits, `Refs #<n>` in the body.

## 4. Verify and open the PR

- Lint, the full test suite and E2E (if the project has it) green, then rebase on
  `origin/main` and run them again.
- Fill in the test checklist in the PR template. For a `fix`, name the regression test.
- Push and open the PR (title = Conventional Commit, body has `Closes #<n>`).
- Wait for CI (`gh pr checks <n> --watch`, in the background if slow). If it fails,
  fix and push again.

## 5. Report and merge

Tell the user: PR link, what changed, how it was tested, anything left open.
Then ask whether to merge it. On a clear yes, merge as described in `workflow.md`, then
`git switch main && git pull --ff-only`.
If the project deploys branches to the lab server, remove this branch's stack there
(see `.claude/rules/lab-server.md`).
