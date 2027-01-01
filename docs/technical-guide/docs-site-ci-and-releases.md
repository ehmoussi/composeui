# Documentation site, CI, and releases

These sections explain how the documentation site is built, what the continuous integration
checks, and how a release is published. [Development](development.md) covers the work of each
change: the setup, the [commands](development.md#commands), the tests, and the code style.

## Documentation site

`make docs` builds the documentation site with Sphinx and MyST into `docs/_build/html`. The site
holds the guides, the pages and the catalog of the widgets, and an API reference. Install the `docs`
group and every extra first, because the API reference imports the application module of each
backend:

```bash
uv sync --group dev --group docs --all-extras
```

- **The guides stay Markdown.** MyST builds the Markdown pages in `docs/` and its guide
  directories. A link from a guide to a file outside `docs/`, such as `../src/examples/gallery.py`,
  goes to that file on GitHub (`docs/conf.py`).
- **The user and technical guides have one page per topic.** The first page of each guide lists its
  pages and their sections. Its `toctree` orders the pages. Add a new page to both lists.
  `docs/widgets.md` lists the pages of `docs/widgets/`, and `docs/deploying.md` those of
  `docs/deploying/`, without their sections.
- **A page that moves keeps its old address.** `docs/_ext/movedpages.py` writes a page at each old
  address, which sends the reader to the new one, at the same section. Add a published page that you
  move or rename.
- **The API reference is built from the docstrings.** Each page in `docs/api/` runs
  `automodule` in an `{eval-rst}` block, because autodoc writes reStructuredText. In a
  docstring, single backticks link to the name they hold. When you add a module to
  `composeui.core`, add its page and its entry in `docs/api/index.md`.
- **The widget catalog is built from the views.** The `widget-catalog` directive
  (`docs/_ext/widgetcatalog.py`) lists each view of the modules of `core/_views/` that has a
  `_renderer_key`, by module, with the first paragraph of its docstring. Each backend column
  shows a screenshot for a renderer in its `RENDERERS`. A new widget or backend is in the catalog
  without a change to `docs/widgets.md`. The "How to use it" link of each view comes from
  `docs/_ext/widgetguide.py`: add a new view there, with the section that explains it.
- **A warning fails the build**, as a broken link or a docstring that autodoc cannot read.
- **The links to the site by its address are checked in the built site.** The README, the
  changelog, `llms.txt`, the users' skill, and some guides link to the site by its address. At
  the end of the build of `main`, `docs/_ext/sitelinks.py` checks that each link reaches a
  built page, and the `id` of its anchor in that page. The built ids, not GitHub's, count: a
  heading with an apostrophe, such as "row's", gives `row-s`.
- **`tests/test_docs.py` checks examples and navigation:** that the examples import only public
  names and run, that a result shown in a comment matches the value of its line, that the
  contents lists follow the pages, that the README's links to the repository's files have a
  target, and the Markdown's form. Read its tests for the full list. `tests/test_llms_txt.py`
  checks that `llms.txt` links to each page and names each module of the API reference.
- **A click on an image opens it in a popup.** `docs/_static/images.js` shows the image at its own
  size, or shrunk to the window when it is larger. The reader can then change its size and move it.
  The script finds the images of a page by itself: write them in Markdown as usual. An image that
  links to another page keeps its link. `tests/test_browser.py` tests the popup.
- **The screenshots of the examples are taken by a script.** `make screenshots` runs
  `docs/screenshots.py`, which writes `docs/images/<example>-<backend>.png` for Qt,
  Textual, and the web, in the light theme. The script sets each example up first, for
  example by filling in its form or running its job, so every backend shows the same
  state. It needs the `browser` group and Chromium, as `make browser-test` does. A screenshot
  with a map also needs a network connection, for the streets of OpenStreetMap: without one, it
  shows the countries. When an example changes what it shows, update its setup in the script, run
  `make screenshots EXAMPLES=<example>`, and commit the images. The script also takes
  `docs/images/quickstart-web.png` for the README. It runs the code of the README's
  quickstart, so run `make screenshots EXAMPLES=quickstart` when the quickstart changes.

- **The widget catalog uses the same script.** Run `make widget-screenshots` to generate the
  images in `docs/images/widgets/`. To capture specific views or form rows, pass their class
  names, for example `make widget-screenshots WIDGETS="ButtonView FormInputView"`. On Windows,
  use `.\make.ps1 widget-screenshots -Widgets ButtonView, FormInputView`. The Qt `MeshView`
  capture needs a display with OpenGL. The samples come from the cards of the
  [widget gallery](../examples-guide.md#widget-gallery) (`src/examples/gallery.py`):
  `docs/widget_previews.py` puts each in a window of its own. A view of the window, such as a
  menu, has its sample in `_samples` of `docs/widget_previews.py` instead. A new view gets its
  card in the gallery, whose tests fail without it. Commit the generated images with the catalog
  change.

- **The user guide and the widget pages also show their Python examples.** Run
  `uv run --group browser python docs/guide_screenshots.py` to capture them in
  `docs/images/guide/`. Pass names such as `searchable-choice` to capture specific examples.
  The script reads the Python snippets from the guide, with the JavaScript files and the
  stylesheets that they name, and supplies any sample data they need.
  It records `javascript-board` as an animated GIF, with Pillow, because a still image doesn't show
  a card that moves.
  Use the catalog images for comparisons that do not accompany a code example.
  The script captures each backend that draws the example, or one with `--backend`. Show these
  images in one row of a table, in the order web, Qt, Textual: `tests/test_docs.py` checks both.
  The Qt captures of the meshes, such as `mesh-field`, need a display with OpenGL: start the script
  with `xvfb-run` on a machine without one.

## Continuous integration

`.github/workflows/ci.yml` runs on every pull request and every push to `main`. It runs the lint,
`make mypy`, `make translations`, and `make test` on Python 3.9 to 3.14, and `make js-check`,
`make browser-test` and `make docs` on Python 3.13. On Windows, it runs
`.\make.ps1 translations test` on Python 3.9 and 3.14. On macOS, it runs `make translations test` on
Python 3.14. A push to `main` runs it on Python 3.9 too. GitHub gives few macOS machines, and
cancels a job that gets none in about 15 minutes, which blocks the merge: a pull request asks for
one machine, not two. It asks for none when it changes only the web backend, Textual, the
translations, the examples or the documentation, except their files that start a server or a
program, or work with the user's files. The `changes` job of `ci.yml` holds the list. A file that
the list doesn't name runs the macOS tests.

A new push to a pull request cancels its run on the older commit. A run on `main`, or one started by
hand, goes on after a new push.

The `without-extras` job runs the tests on Python 3.9 without any extra, as an app with one backend
installs ComposeUI. The `specs` job runs `make specs`. It runs only for a change of `specs/`, the
modules that the specs model, the `Makefile` or `ci.yml`. When the pull request changes
`EVERYSTATE_VERSION` or its SHA-256, the job also checks the specs with TLC, on the runner's Java.
When it runs, the "Required checks" job needs it to pass. Run `make check test` before you commit.

To check a pushed branch before its pull request, start the workflow by hand:
`gh workflow run ci.yml --ref <branch>`. It compares the branch with `main`, and runs the checks
that a pull request would run, except `repeat` and `slow`, which need a pull request. It tests fewer
versions of Python than a pull request, to leave machines to the other runs: 3.9 and 3.14 on Linux,
and 3.9 on Windows and macOS. A pull request leaves out Python 3.9 on macOS, so this run is the only
one to test it before the merge. Its last job is "Checks started by hand", not "Required checks": it
doesn't count for the merge.

A list of files can miss a change that acts otherwise on macOS, draws meshes otherwise, or no longer
follows a spec. To run one of these jobs all the same, name it:
`gh workflow run ci.yml --ref <branch> -f only=macos` (or `mesh`, or `specs`). On macOS, this run
tests Python 3.9 only. GitHub doesn't wait for it before a merge.

On a pull request, the `repeat` job runs each test module that the pull request adds or
changes on Windows with Python 3.9, the slowest runner. It runs each module 20 times, and
fewer when many modules change, down to 3 times. A test that races a timer or another thread
can pass one run by chance. Repeated, it fails there before it reaches `main`. The job leaves
out `tests/test_browser.py`, and runs only when a test module changes. The `slow` job runs the
same modules with `make slow-test`, on Linux with Python 3.9: there, such a test fails each
time, without luck. The "Required checks" job needs both to pass when they run.

The existing mypy matrix checks source, examples, and tests together. Separate jobs run
`make pyright`, `make pyrefly`, and `make ty` on tests on Python 3.9, matching their
configuration. Failures in these jobs fail the workflow. Run `make typecheck` locally to
run all four type checkers.

`.github/workflows/pull-request.yml` runs on each pull request. It runs `.githooks/` on its
branch and on each of its commits, and refuses a fix-up commit.

A change of the documentation and the benchmarks' results only, in `docs/`, the Markdown files
and `benchmarks/results/`, runs only the `docs` job. That job also lints the Python files of
`docs/` and runs `tests/test_docs.py`. A change of `docs/_static/images.js`
or `docs/_static/images.css` also runs the jobs of a change of the code: the `browser` job tests
the popup of the images.

On a push to `main` or a `v*` tag, the `pages` job publishes two versions to GitHub Pages.
Current `main` is at https://ehmoussi.github.io/composeui/. The latest release is at
https://ehmoussi.github.io/composeui/stable/. The sidebar dropdown selects either version.
A pull request builds both versions without publishing them.

The docs job selects the highest version tag that matches `v[0-9]*`. It builds that tag's
guides, widget pages, and API reference in a separate environment. Only `docs/conf.py`,
the sidebar templates, and the files of `docs/_static/` come from the current site.
`COMPOSEUI_DOCS_REF` sets the version label, repository links, and canonical URL.
`COMPOSEUI_DOCS_LATEST_TAG` sets the release option. Without it, the build uses the highest
local version tag. A local `make docs` build defaults to `main`. Each version generates its
own `sitemap.xml` with its published URLs. Switching versions opens that version's home page.

## Release

`.github/workflows/release.yml` publishes the package to PyPI with
[Trusted Publishing](https://docs.pypi.org/trusted-publishers/): PyPI trusts the workflow,
so the repository stores no token.

Once, on [PyPI](https://pypi.org/manage/account/publishing/) and on
[TestPyPI](https://test.pypi.org/manage/account/publishing/), add a publisher for the
project `composeui`: the owner `ehmoussi`, the repository `composeui`, the workflow
`release.yml`, and the environment `pypi` (`testpypi` on TestPyPI). In the repository's
settings, add the two environments.

To release a version, for example 0.3.0:

1. Run `make type-coverage`, and read its list of each `Any` and ignore in `src/`.
   - Fix an `Any` that reaches the callers, such as a function's return.
   - Keep an `Any` for `*args` and `**kwargs` passed on to a toolkit, for JSON data, and in
     an override of a method that its base class declares with `Any`.

   The command has no minimum, and does not fail on its percentages. They count the
   annotations, not how far an `Any` reaches. The command does not list the attributes
   without an annotation, such as `self.low = 0`: the type checkers infer their types.
2. On `main`, give the version's entry in `CHANGELOG.md` its date
   (`## [0.3.0] - 2026-11-20`), under an empty `## [Unreleased]`, and update the links at the end
   of the file. Set the `composeui-version` of the agent skill and its text to the minor version
   (`0.3`). Change the versions given as examples in the skill,
   [Using a coding agent](../user-guide/coding-agents.md) and
   [Extend ComposeUI](extending.md).
3. Tag `main`'s commit, and push the tag. Name the commit: a pull request's merge makes a new
   commit, so its branch's commit is not in `main`'s history, and a tag on it would leave the
   next development versions counting from the previous tag.

   ```bash
   git fetch origin
   git tag -a v0.3.0 -m v0.3.0 origin/main
   git push origin v0.3.0
   ```
4. In the run of the Release workflow, approve the deployment to `testpypi`, then the one to
   `pypi` (Review deployments). Each environment asks for a reviewer.
5. Once the version is on PyPI, update the script metadata of the examples in `src/examples/`.
   Require the new minor version (`composeui[web]>=0.3`), and remove each
   `[tool.uv.sources.composeui]` table, which takes ComposeUI from `main`, or from a commit of it,
   for a name that no release had. Then run each command that the
   [examples guide](../examples-guide.md) gives for a copy of a script, from an empty folder.

The tag's commit must be on `main`: the workflow stops otherwise. It runs the tests again,
then builds the package. Before it publishes, the workflow
checks that the build's version is the tag's, and that `CHANGELOG.md` has a dated entry for
it; the tests check the skill's version. Then it publishes to TestPyPI. On Python 3.9 and
3.13, it installs the version from there with the `web` extra, takes its dependencies from
PyPI, imports each public module of `composeui.core` and runs `composeui --help`. Only then does it
publish to PyPI, and create the tag's GitHub release, with the changelog entry as its notes
and the built files. TestPyPI keeps a version that is already there, so a rerun of the tag
does not fail on it. TestPyPI can list a new version late: the install waits up to 20 minutes
for it. If it still fails, rerun the failed jobs.

A manual run of the Release workflow, in the repository's Actions, is a dry run: it stops
after the install from TestPyPI. It publishes a development version of the commit that it
runs on. setuptools-scm numbers it after the last tag, with its next patch version, such as
`0.2.1.dev12` after `v0.2.0`: only the tag gives the release's version.
