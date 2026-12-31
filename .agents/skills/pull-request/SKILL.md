---
name: pull-request
description: "Use before pushing a ComposeUI branch, opening or updating a pull request, writing its title or body, rebasing it, following its CI, or handling two pull requests that conflict or depend on each other. Holds the checks to run before a push, how to start a CI job that the branch's files don't start, and the rules of a rebase."
---

# Pull Request

- Push a branch or open a pull request only when the user asks.
- A pull request holds closely related features or fixes, such as a view and an option of
  it, a commit each. Put unrelated changes in separate pull requests. Start the branch from an
  up-to-date `origin/main`.
- A pull request is complete when it opens: its tests, its docs, and its `CHANGELOG.md`
  line are in the commit that changes the behavior, as the approved plan says.
- **Before you push,** run `make check test`. Also run `make typecheck` after a change to
  `tests/`: Pyright, Pyrefly and ty check the tests in CI, and `make check` runs none of
  them. Run `make slow-test SLOW_TESTS=...` on the test modules that you change. Run
  `make docs` after a change to `docs/`, the README, or a docstring, and `make browser-test`
  after a change to the page's scripts or a web renderer. Run them again after a rebase,
  unless its only conflicts were in `CHANGELOG.md` or other Markdown files: then CI runs them
  on the pushed branch.
- When pull requests depend on each other, open one at a time. Push the next once the
  previous one merges, rebased on `origin/main` and checked again.
- Of two pull requests that conflict, the one with the lower number goes first. Rebase yours on
  the other's branch at once, and open it as a draft on `main`. Rebase it again when that branch
  changes. Once the other merges, rebase only your commits on `origin/main` and push, but only when
  needed: yours conflicts with `main`, its CI isn't green, or `main` got something else that its CI
  didn't test. A needless push runs the whole CI again. If the other closes without a merge, always
  rebase: yours would bring its commits. Then take yours out of draft.
- When the wait gets too long, ask the user what to do.
- The title is the commit's subject, or for several commits, one subject that covers them.
  The body says what was wrong or missing, what changes, and which tests cover it, commit by
  commit, without AI attribution (see "Commits" in `AGENTS.md`).
- Write the body for a reviewer who did not see the conversation, not as a reply to the
  user: no "I", "you", "as asked" or "as discussed", no thanks or apologies. Describe the
  code and its behavior, in the style of the documentation (see the `documentation-style`
  skill).
- When a check fails for an unrelated reason, such as a flaky browser test, show that
  `main` fails the same way before you say so.
- After you push, follow the pull request's CI until it passes, or until each failure left is
  one that the branch does not cause. Fold each fix into the commit that it belongs to, run the
  checks of "Before you push" again, push with `git push --force-with-lease`, and follow the CI
  again. Never merge a pull request: the user merges it.

## CI jobs that the branch doesn't start

"Continuous integration" in the
[technical guide](../../../docs/technical-guide/docs-site-ci-and-releases.md#continuous-integration)
says which job runs when.

- CI chooses the `macos`, `mesh` and `specs` jobs from the files that the branch changes. When it
  leaves one out and your change can still break it, run it with
  `gh workflow run ci.yml --ref <branch> -f only=macos` (or `mesh`, or `specs`). Examples for macOS
  are how the app stops, a process, a file's path, or a keyboard shortcut. On macOS, this run tests
  Python 3.9 only. GitHub doesn't wait for it: tell the user to wait for it before the merge.
- To check a pushed branch before its pull request, run `gh workflow run ci.yml --ref <branch>`. It
  runs the checks of a pull request but `repeat` and `slow`, on fewer versions of Python, and
  doesn't count for the merge.
