---
name: release
description: Prepare and publish a new release (SemVer tag, changelog, GitHub release). Use when the user types /release or asks in plain language to make, cut, create, ship or publish a release or new version, e.g. "make a new release", "let's release", "ship v0.3", "släpp en ny version", "gör en release". Also use when the user asks what the next version would be or what is unreleased.
---

# Release

Run this from the main checkout on `main`, not from a feature worktree.
If you are in a worktree (`git rev-parse --show-toplevel` contains `.claude/worktrees/`),
stop and ask the user to run the release from a session without the worktree toggle.

If the user only asked what is unreleased or what the next version would be,
do steps 1–4 and stop after showing the proposal.

If the user named a version (e.g. "release v0.3.0"), use it, but warn if it does not
match what the rules below suggest.

A release usually follows one or more merged PRs.

## 1. Preconditions

```
git fetch origin --tags
git status
git checkout main && git pull --ff-only
```

- Working tree must be clean. If not, stop and report.
- The CI workflow must have passed on exactly this commit. Other workflows (security scan,
  image publishing) do not count:
  `gh run list --workflow ci.yml --commit "$(git rev-parse HEAD)" --json conclusion -q '.[0].conclusion'`
  must print `success`. If it is empty, failing or still running, stop and report.

## 2. What is unreleased

- Last tag: `git describe --tags --abbrev=0` (no tags → first release, propose `v0.1.0`).
- Commits since then: `git log <last-tag>..HEAD --pretty=format:"%h %s"`.
- Merged PRs since then: `gh pr list --state merged --base main --search "merged:>=<date of last tag>" --json number,title,labels`.
- If there is nothing unreleased, say so and stop.

## 3. Propose the version

Judge each merged PR by the size of the change. The largest one decides. The first release
is `v0.1.0`; Claude proposes, the user decides:

- **Minor change** → patch, `v0.1.x`: bug fixes, small tweaks, docs, chore, ci, dependency bumps.
- **Big change** → minor, `v0.x.0`: new features (usually `feat`) or noticeably new behavior.
- **Major change** → major, `vx.0.0`: breaking changes (`!` / `BREAKING CHANGE`), rewrites,
  a new generation of the product. Always call this out and ask; never assume it.

Commit types are a hint, not the rule: a tiny `feat` can be a minor change, and a large
`refactor` that changes behavior can be a big one. Explain your reasoning in one line per PR.

## 4. Draft release notes

Group by type, newest first, each line with its PR number:

```
## [X.Y.Z] - YYYY-MM-DD
### Added        (feat)
### Fixed        (fix)
### Changed      (refactor, perf, breaking changes — mark breaking with **BREAKING**)
### Other        (docs, chore, ci — only if relevant to users)
```

## 5. STOP and ask for approval

Show the user: proposed version, why, the release notes, and any warnings.
Do not continue until the user explicitly approves in chat (in any language, e.g. "ok",
"kör", "go"). The approval covers this version and these notes, including merging the
release PR in step 6. If the user changes the version or notes, show them again.

## 6. Release PR

```
git checkout -b release-vX.Y.Z
```

- Insert the release notes at the top of `CHANGELOG.md` (below the header, above older entries),
  and move anything under `[Unreleased]` into the new section.
- Bump the version in the project's version file(s) if the stack has one
  (e.g. `pyproject.toml`, `package.json`), and regenerate lockfiles that record the
  project's own version (e.g. `uv lock`, `npm install --package-lock-only`), so CI's
  locked install does not fail. Grep for the old version to catch other copies
  (Dockerfile labels, constants).
- Commit: `chore(release): vX.Y.Z`
- Push (`git push -u origin release-vX.Y.Z`) and open the PR: `gh pr create --title "chore(release): vX.Y.Z" --body "Release vX.Y.Z"`
- Wait for CI: `gh pr checks <n> --watch`. If it fails, stop and report.
- Merge it (covered by the approval in step 5): `gh pr merge <n> --squash`.
  Only this release PR, and only if it contains nothing but the changelog and version bump.

## 7. Smoke test the release commit

```
git checkout main && git pull --ff-only
```

- The CI workflow (lint, tests and E2E, see `.claude/rules/testing.md`) must have passed
  on the merge commit, checked the same way as in step 1. The run starts when the release
  PR merges; if it is still running, wait for it (`gh run watch <id>`). If it fails, stop
  and report.
- Smoke test what will be released, not the branch:
  - `docker-lab` projects: deploy `main` to the lab server (`.claude/rules/lab-server.md`,
    branch folder and compose project `release-vX-Y-Z`, with dashes because compose
    project names cannot contain dots), check the app starts and its main page or health
    endpoint answers, run the E2E command against it if it has one, then remove the stack.
  - Other projects: build the release artifact the way users get it (package, binary,
    image) and run it once (e.g. `--version` plus one real command).
- If the smoke test fails, do not tag. Stop, report, and fix it with a `fix:` issue first.

## 8. Tag and publish

```
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
gh release create vX.Y.Z --title "vX.Y.Z" --notes-file <file with the release notes>
```

Tags are never moved or deleted.

## 9. Report

Give the user the release URL (`gh release view vX.Y.Z --json url`) and a one-line summary.

## Hotfix (something in the latest release is broken)

- Create a `fix:` issue and fix it with `/task` like any other change (a `fix:` PR).
- Then run this skill as usual: only `fix` commits since the last tag → patch version.
- Never move or re-create an existing tag. A bad release is fixed by a new release.
  If it must not be used, mark it in the GitHub release notes instead.
