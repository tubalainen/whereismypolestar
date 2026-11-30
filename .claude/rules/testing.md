# Testing rules

Commands are in the Commands table in CLAUDE.md. A project with E2E lists its E2E command there too.

## Kinds of tests

| Kind | What it checks | Example (web app / API) |
|---|---|---|
| Unit | One function or class, no network, disk or database | `calculate_total()` returns the right sum, including for an empty cart |
| Integration | Several parts together with real dependencies (database, queue, file system) | `POST /orders` writes a row to a test database and returns 201 |
| End-to-end (E2E) | The running app from the outside, the way a user or client uses it | A browser test logs in, adds an item and checks out against the app started with `docker compose up` |

Most tests should be unit tests. Integration tests cover the seams. A few E2E tests cover the main user flows, not every edge case.

## Regression rules

- **The full suite runs on every PR.** CI runs all unit and integration tests (and E2E when the project has it) on every pull request, not only the tests near the change. A PR with a red suite is not merged.
- **Every fix gets a regression test.** A `fix` adds a test that fails before the fix and passes after it. Write the test first, watch it fail, then fix. State in the PR which test it is.
- **New behavior gets tests.** A `feat` adds tests for the new behavior. A `refactor` keeps the existing tests green without changing them, unless the PR says why.
- **Never delete or skip a failing test to get CI green.** Fix the code, or fix the test if it is wrong and say why in the PR.

## When E2E is optional

E2E is required for projects with a user interface or a network API that others call. It is optional for a library, a CLI or a script where integration tests already exercise the public interface.

A project without E2E says so in the CLAUDE.md Commands table: an `E2E` row set to `none`, with one line on why (for example "none: library, the public API is covered by integration tests"). A PR in such a project says "E2E: not applicable" in its test notes.
