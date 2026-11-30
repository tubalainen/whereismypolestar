# Releasing the kit

This file is about releasing `claude-baseline` itself. It is not copied into projects
(START-HERE step 3 leaves it out). Projects release with `/release` from the `release`
add-on.

## 1. Gate

- `main` is clean and up to date, and the CI workflow passed on exactly `HEAD`:
  `gh run list --workflow ci.yml --commit "$(git rev-parse HEAD)" --json conclusion -q '.[0].conclusion'`
  prints `success`.
- Decide the version the same way `/release` does (patch, minor, major) and write the
  release notes from the merged PRs since the last tag.

## 2. Smoke test (before tagging)

The kit has no app to run, so the smoke test is a real bootstrap, done in a fresh session
from the current `main`. It was first done for v0.2.0 (findings fixed in #9).

1. In a new, empty folder under `Q:\Claude\`, start a session and follow `START-HERE.md`
   with a small web app (pick `docker-lab` and `release`, plus any add-on the release
   changed). Use a new throwaway repo per release, `tubalainen/baseline-smoketest-vXYZ`
   (e.g. `baseline-smoketest-v040` for v0.4.0). Claude cannot delete repos (the kit's
   `settings.json` denies `gh repo delete`), so the user deletes old smoke-test repos
   themselves.
2. Check each part works end to end:
   - bootstrap: no `{{...}}` left, first CI run green (on the lab runner if the repo is
     private, see `addons/docker-lab/ADDON.md`);
   - `/backlog` creates an issue, `/task <n>` opens a PR with the test checklist filled in
     and a regression test for a `fix`, CI is green, merge on the user's yes;
   - the lab-server deploy starts the app and the URL answers;
   - `/release` cuts `v0.1.0` in the smoke test repo, including its smoke test step.
3. Write down every finding. Anything that breaks a step blocks the release: fix it with
   an issue and PR first, then repeat the smoke test for the parts it touched.

## 3. Tag and publish

```
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
gh release create vX.Y.Z --title "vX.Y.Z" --notes-file <file with the release notes>
```

Tags are never moved or deleted. A bad release is fixed by a new release.
