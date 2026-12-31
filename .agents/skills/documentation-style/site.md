# The documentation site

`make docs` builds the site with Sphinx and MyST into `docs/_build/html` (not committed).
Install it once with `uv sync --group docs --all-extras`. Any warning fails the build,
in CI too. The technical guide ("Documentation site") explains it for contributors.

- **Every page is in a `toctree`.** Add a new page of `docs/` to the `toctree` of
  `docs/index.md`, `docs/user-guide.md`, `docs/widgets.md`, `docs/deploying.md`,
  `docs/technical-guide.md`, or
  `docs/api/index.md`, and a line for it on that page. When you move a published page, add its old
  address to `docs/_ext/movedpages.py`, which redirects it.
  A page outside every `toctree` fails the build.
- **Links stay relative Markdown links**, as GitHub reads them. A link between pages of
  `docs/` resolves in the site. A link to a file outside `docs/`, such as
  `../src/examples/gallery.py` or `../README.md`, goes to that file on GitHub
  (`docs/conf.py`). Do not write GitHub URLs by hand.
- **Anchors go to level 3.** `#core-concepts` links work for `#`, `##`, and `###`
  headings only (`myst_heading_anchors = 3`). Do not link to a `####` heading. Keep each
  heading unique in its page, so that a link to it has one target.
- **A link to the site by its address takes the built page's id.** The README, the
  changelog, `llms.txt`, and the users' skill link to
  `https://ehmoussi.github.io/composeui/...#anchor`. `make docs` checks each against the built
  pages (`docs/_ext/sitelinks.py`). The built ids differ from GitHub's for an apostrophe:
  "row's kind" gives `row-s-kind`. A relative link in `docs/` keeps GitHub's id
  (`#paths-by-the-rows-kind`), which MyST maps: copy a link by address from the built page.
- **The API reference follows the modules.** When a module is added to `composeui.core`,
  or a backend's application module, add its page in `docs/api/` with an `{eval-rst}`
  block that runs `automodule`, as the other pages do. Autodoc writes reStructuredText,
  which a plain MyST directive would read as Markdown. When a module is removed or renamed,
  change its page.
- **The widget catalog builds itself.** It lists each public view of
  `composeui.core.view` with a `_renderer_key`, or a `_field_renderer_key` for a form row,
  the first paragraph of the view's own docstring, and whether each backend's `RENDERERS`
  has its key. A new view needs no change to
  `docs/widgets.md`, but its section goes in `docs/_ext/widgetguide.py`, for its "How to use it"
  link. Give it a class docstring whose first paragraph says what it shows,
  in one sentence, else its row is empty.

## A new widget

When the feature is a new widget, the widget catalog lists it from its class docstring.
Add its card to the widget gallery (`src/examples/gallery.py`), whose tests fail without it.
Delete its item in `ROADMAP.md`, which keeps only the work that is left. Add it to the summary of
its page in `docs/_site/llms.txt`, and to the list of larger views in "Building views" if it is one.
When its web renderer makes a decision that isn't obvious, explain it in the page of the web
backend's design that covers its subject, such as "The page's scripts". Keep the list of pages in
`docs/user-guide.md` in step with the `##` and `###` headings of the pages. A new page of
`docs/widgets/` goes in the list and the `toctree` of `docs/widgets.md`.
