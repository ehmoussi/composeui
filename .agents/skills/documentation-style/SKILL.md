---
name: documentation-style
description: "Use before creating, editing, moving, or reviewing ComposeUI documentation: README.md, docstrings, files under docs/ (the guides and the Sphinx site: index.md, widgets.md, api/, conf.py, _ext/), CHANGELOG.md, ROADMAP.md, AGENTS.md, and skills under .agents/skills/, including documentation updates within coding tasks such as a new view, backend, or behavior change. Applies ASD-STE100 writing principles, the repo's document split, and technical accuracy against the code while allowing structure and content to evolve with the task."
---

# Documentation Style

Use ASD-STE100 principles to make ComposeUI documentation easier to read.
For language-only edits, simplify the English, not the meaning. For feature updates
or restructuring, change the content and organization as the task requires.
These are writing guidelines, not a fixed document template.
Do not claim formal STE compliance or certification
without a separate check against the applicable standard and dictionary.

Docstrings are documentation too: the site's API reference and widget catalog show them.
Write them with the rules of "Write clear technical English" and
"Preserve the technical contract", and keep them brief, as `AGENTS.md` asks.

- **Keep the repo's form.** A class docstring starts with what the view or object is,
  such as "A button the user clicks to act on what the page shows". A function docstring
  starts with an imperative verb (ruff's `D401`). A `#:` comment on a field says what the
  field holds, in a few words.
- **Make the first paragraph stand alone.** The widget catalog shows the first paragraph
  of a view's docstring. Write it as one sentence that a reader understands without the
  code.
- **Keep the markup of the site.** "Keep the documentation site building" says what a
  docstring must keep for Sphinx.
- **Write for the API's users, not its maintainers.** The API reference shows every
  public docstring. Leave out roadmap items, a prototype status, and "it can change in any
  release": the whole API can before 1.0, as the README says. Put them in `ROADMAP.md` or in
  a code comment.
- **Keep it true as the code changes.** When code moves out of a module, or a function
  becomes a method, read the module's and the class's docstrings again. A summary that
  names "the helpers" must still match what the module holds.

Code comments are out of scope. Follow the code style in `AGENTS.md` for them: comments
explain *why*.

## Choose the right location

Each document has one audience:

| Document | Audience | Owns |
| --- | --- | --- |
| `README.md` | First-time users of ComposeUI | What the library is, why to use it, installation, quickstart, and links to the guides |
| `docs/user-guide.md` | App developers who use ComposeUI | The user guide's introduction, and the list of its pages with their `##` and `###` headings |
| `docs/user-guide/*.md` | App developers who use ComposeUI | One page per topic that is not a widget, such as forms or translation: one section per feature, and the differences between the backends |
| `docs/examples-guide.md` | App developers who learn from the example apps | One section per app in `src/examples/`: what it shows, with links to the user guide and the widget pages, and how to run it |
| `docs/technical-guide.md` | Contributors to ComposeUI | The technical guide's introduction and list of pages |
| `docs/technical-guide/*.md` | Contributors to ComposeUI | The architecture, web backend design, reloading, adding a widget or a backend, and development |
| `docs/index.md` | Readers of the documentation site | The home page: one line per page of the site, and the `toctree` that orders them |
| `docs/widgets.md` | App developers who look for a widget | The list of the pages of the widgets, and the widget catalog, which the `widget-catalog` directive builds from `composeui.core.view` |
| `docs/widgets/*.md` | App developers who use a widget | One page per family of widgets, such as tables or charts: one section per widget and feature |
| `docs/deploying.md` | People who serve a web app to other users | The list of the pages about deploying |
| `docs/deploying/*.md` | People who serve a web app to other users | One page per subject, such as a reverse proxy: one section per setting or step |
| `docs/api/*.md` | App developers who need the exact API | One page per module, built from its docstrings by `automodule` |
| `docs/_site/llms.txt` | Language models | The site's `llms.txt`: a summary and one link with a one-line description per page of the site, which `html_extra_path` (`docs/_site/`) copies to the site root |
| `docs/_site/skills/composeui/SKILL.md` | Coding agents that write a ComposeUI app | The skill that users install: the rules for an app's code, a minimal app, and links to the site |
| `CHANGELOG.md` | Users who upgrade | The changes that users see, one section per release, with "Unreleased" at the top |
| `ROADMAP.md` | Maintainers | The goal, the principles, and the work left to do, one item per line or two, by topic and horizon |
| `AGENTS.md` | Coding agents | What each task needs: setup, commands, the rules that most changes meet, the plan, commits, and which skill to load |
| `.agents/skills/*/SKILL.md` | Coding agents | The rules of one subject or a focused workflow, such as `test-audit`; a long table or a part that few tasks need goes in a file beside `SKILL.md` |

`README.md` is also the package's long description on PyPI (`readme` in
`pyproject.toml`). Write it for a reader who has not seen the code.

- Keep `README.md` concise and useful to a first-time user. Explain the
  project before setup details. Make the next useful action easy to find.
- Put detailed usage and backend information in the user guide and the widget pages, how to serve a
  web app to other users in the pages of Deploying, and architecture and development information in
  the technical guide. Put what an example app shows in the examples guide, and link to the user
  guide or the widget pages for how each feature works. Add links from `README.md` where readers
  need them.
- When you move a section from `README.md` to `docs/`, leave a link in `README.md`
  where readers expect it.
- Give each user-facing feature its own section or document, such as "Tabs" or
  "Resizable panes". Put a sub-feature under a lower heading in it,
  such as "Sorting and filtering" under "A table of records".
- Put a widget's section in the page of `docs/widgets/` that covers its family, such as `tables.md`
  for a table, and another feature's in the page of `docs/user-guide/` of its topic. The form and
  its basic fields, a layout, a part of the main view, and the language and theme menus go in
  `docs/user-guide/`, whose pages own their topics. Add a page for a new topic. A page
  with one section has that section's title as its own; a page with several sections has a title
  of its own, and one sentence that says what its sections cover.
- Put related features next to each other. Put a new section where a reader who
  follows the guide in order needs it, not always at the end.
- Order sections for the intended audience. Add, remove, split, merge, or reorder
  sections when this improves the document or meets the user's request.
- Put internal decisions that users do not see in the technical guide, such as "Design of the web
  backend" and the pages after it, or in a code comment. Do not put them in the user documentation,
  nor in `ROADMAP.md`, which keeps only the work that is left.
- Put agent-only rules in `AGENTS.md` when most tasks need them, else in the skill of their subject.
  Do not put them in the user documentation.
- Include examples and links to `src/examples/` when they help readers.
  Avoid explanations that only repeat obvious interface actions or nearby text.
- Prefer one authoritative copy of each procedure. Link to it rather than
  maintaining duplicate instructions. Keep distinct procedures for different audiences.
  The technical guide ("Development") holds the setup, the commands, the tests and the code style
  for contributors. `AGENTS.md` and the skills repeat some of them: when one changes, change each
  copy.
- Group related topics under meaningful headings. Give independent topics their
  own sections instead of placing them under an unrelated heading.
- Keep contents lists, navigation, and in-page links such as `[Pages](#pages)`
  consistent with the current structure.

Use a different structure when it fits a document's purpose better.
The split above is a useful starting point, not a permanent requirement.

## Keep the documentation site building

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
- **Docstrings are reStructuredText.** In a docstring, single backticks link to the
  Python name they hold (`default_role = "py:obj"`), and `#:` comments document fields.
  Do not put Markdown or MyST syntax in a docstring.
- **The widget catalog builds itself.** It lists each public view of
  `composeui.core.view` with a `_renderer_key`, or a `_field_renderer_key` for a form row,
  the first paragraph of the view's own docstring, and whether each backend's `RENDERERS`
  has its key. A new view needs no change to
  `docs/widgets.md`, but its section goes in `docs/_ext/widgetguide.py`, for its "How to use it"
  link. Give it a class docstring whose first paragraph says what it shows,
  in one sentence, else its row is empty.

## Document a feature

A feature's or a widget's section usually has this content, in this order:

1. One or two sentences: what the view or feature does, and a typical use.
2. A short Python example that imports `composeui as cui` and writes `cui.<name>`. Use
   `@cui.define_view` and `attrs` fields as the other examples do.
3. The attributes and signals that the reader uses, and the behavior that a
   reader cannot guess, such as what is saved with the state and what is not.
4. What each backend shows, with the toolkit widget, for example:
   "Qt shows a `QTabWidget`, Textual a `TabbedContent`, and the web a row of tabs."
   Say clearly when a backend behaves differently or does not support the feature.
5. A link to an example app in `src/examples/` that uses the feature. From `docs/user-guide/` or
   `docs/widgets/`, the link is relative, such as `../../src/examples/pipecatalogue.py`.

Use only names of `composeui.__all__`.

When the feature is a new widget, the widget catalog lists it from its class docstring.
Add its card to the widget gallery (`src/examples/gallery.py`), whose tests fail without it.
Delete its item in `ROADMAP.md`, which keeps only the work that is left. Add it to the summary of
its page in `docs/_site/llms.txt`, and to the list of larger views in "Building views" if it is one.
When its web renderer makes a decision that isn't obvious, explain it in the page of the web
backend's design that covers its subject, such as "The page's scripts". Keep the list of pages in
`docs/user-guide.md` in step with the `##` and `###` headings of the pages. A new page of
`docs/widgets/` goes in the list and the `toctree` of `docs/widgets.md`.

## Keep the rest in step

- **A name or a behavior that changes.** Search `README.md`, `docs/` and the docstrings for it, and
  fix every place.
- **The users' skill.** When a rule of the API changes (a name, a signal argument, the state rules),
  change `docs/_site/skills/composeui/SKILL.md` too. Change its `composeui-version` on the release
  of a new minor version.
- **The path of a new user.** It is the README's installation and quickstart, then the user guide's
  "Core concepts", "Building views", "Laying out views" and "Forms", then the pages for the reader's
  work, data or simulation, then "Where to start" in the examples guide. The README and
  `docs/index.md` give the same pages in the same order (`tests/test_docs.py`). Introduce a name
  before an example uses it, or link to its section.

## Write a code example

`tests/test_docs.py` runs each Python block that defines every name it uses. It runs the block
under a name other than `"__main__"`: put `run(...)` under `if __name__ == "__main__":`, so that
it starts no backend in the test. A block that defines `test_` functions runs under pytest.

- **Make each example run.** Prefer a complete example to a fragment. A fragment reads names
  that the page defines elsewhere: a test checks its imports, but no test runs it. Before you
  commit a fragment, run it in the scratchpad with the code that it needs.
- **Define every name in an example that defines a view.** A reader copies it whole, so define its
  child views and its records too, in a few lines (`tests/test_docs.py` checks it). In a short
  example that changes a view, say what a name stands for when the text doesn't, such as
  "Here, `table` is a `TableView`".
- **Run what the text says, not only the definitions.** An example that only defines views
  checks only that they build: no callback runs. When the text says what a click or a callback
  does, run it. Build the main view with `Application(build_main_view=...)`, emit the signal,
  and read the views.
- **Show a result as a literal at the end of its line.** Write it as a Python literal in a
  comment, such as `counts = histogram(samples, edges)  # (1, 3)` or
  `print(names)  # ['Ada']`. Text can follow a colon and a space:
  `scale.color(None)  # None: no color`. In a complete example, the test checks it: the `repr`
  of the value equals the literal's, and the text that `print` shows equals the comment.
- **Put each result where the test reads it.** The test reads a result on a top-level line only:
  an expression, a `print` of one value, or an assignment `name = value`. For a statement on
  several lines, it reads the comment of the last line. It fails on a result anywhere else, such
  as in a `with` block, and on a result in an example with `test_` functions.
- **Use an `assert` for the other results:** in a test example, for a result too long for its
  line, for a string that `print` shows, and for a value whose `repr` is not a literal.
- **Put no colon after a value that starts an explanation.** The test reads
  `# 0: the first row` as a result. Write `# 0 for the first row` instead.

## Document an example app

An example section in `docs/examples-guide.md` usually has this content, in this order:

1. One sentence: what the app is, with a link to its file in `src/examples/`.
2. The command that runs it, with its default backend and the other `--backend` values.
3. A table of its screenshots on Qt, Textual, and the web, from `docs/images/`.
4. A list of what it shows, each feature linked to its section in the user guide or the widget
   pages.

When you add an example, also add its row to the overview table and its entry in the contents
list (`tests/test_docs.py` checks them), and its setup to `docs/screenshots.py` and run
`make screenshots EXAMPLES=<example>`. When the README's quickstart changes, run
`make screenshots EXAMPLES=quickstart`: the script runs the quickstart's code from the README.
When an example changes what it shows, update its section, its row, and its screenshots. The
module docstring of each example is the first source for what it shows: check it against the code.
Do not document an example that is not committed.

## Write a changelog line

A change that users see gets a line under "Unreleased" in `CHANGELOG.md`. Read the whole
"Unreleased" section before you write it:

- **Change the line of a feature that is not released yet.** When "Unreleased" already has a
  line for the feature, change that line. Do not add a line that corrects or contradicts it:
  users never saw the first version.
- **Put the line in its subsection.** "Added" holds what is new, "Changed" what works in
  another way, and "Fixed" what was wrong. A change that can break an app goes in "Changed",
  even when it comes with a new feature, such as a field whose type changes. A removal goes in
  "Changed" too: this file has no "Removed" or "Deprecated" subsection.
- **Mark a change that can break an app.** Put it in "Changed", as above, and start its line
  with `**Breaking:**`. Then say what stops working and what an app does instead, such as a
  name to rename or a setting to add.
- **Say each change once.** When two lines of "Unreleased" describe the same case, read the
  code and keep one true line.
- **Put the line next to a line on the same topic, not first.** Two pull requests that each
  add a line at the top of a subsection conflict, and the one that merges second needs a rebase
  and a new CI run.

## Write clear technical English

- Write short sentences. Give each sentence one main idea.
- Use short paragraphs that explain one topic.
- Prefer active voice and name the component that performs the action,
  such as the view, the renderer, the backend, or the user.
- Use direct instructions: "Set," "Run," "Select," and "Restart."
- Put conditions before instructions when readers need the condition first.
- Use numbered lists for ordered steps. Use bullets for options and inventories.
  In a bullet list of behaviors, start each bullet with a bold lead-in, such as
  "**One app state per browser.**" in the web backend's differences.
- Split long lists and sentences instead of removing technical information.
- Use one term consistently for each concept. Avoid stylistic synonyms.
  Use the repo's terms: view, main view, renderer, backend, model, signal, job, page.
  Use the backend names Qt, Textual, and the web.
- Replace complex everyday words with simpler words when the meaning stays the same.
- Avoid ambiguous pronouns, noun chains, and unexplained slash combinations.
- Keep necessary software and domain terms. Explain them when the audience needs it.
- Put code names in backticks: classes, attributes, signals, modules, paths, commands,
  extras, and `make` targets.
- Keep exact UI labels and key names, such as "Save", "Alt+Shift+S", or the arrow keys.
- Preserve existing icons and useful visual cues during wording edits. Simplifying
  English does not require removing them.

Use sentence length as a review signal, not a reason to damage meaning.
Aim for no more than 20 words in procedural sentences and 25 words in descriptive
sentences where practical. Split a longer sentence or use a list. Do not shorten
an exact identifier, command, or technical term to meet a word limit.

Wrap Markdown prose at 100 characters or less, as the code is, but never inside a link,
inline code, or a table row (`tests/test_docs.py` checks it).

## Preserve the technical contract

For language-only edits, preserve:

- Commands, code examples, paths, URLs, identifiers, and UI labels.
- Class, attribute, signal, and metadata names, such as `SplitterView`, `sizes`,
  `resized`, and `STRETCH`.
- Extras (`pyside6`, `tui`, `web`, `report`), `--backend` values, and `make` targets.
- Versions, units, numeric limits, defaults, and configuration values,
  such as `42rem`, 24 rows, or `session_ttl`.
- Preconditions, optional features, ordering, scope, and version isolation.
- Differences between the backends, and the backends that a feature supports.
- What is saved, loaded, or reset with the state, and what is not.
- Warnings, security requirements, licenses, attribution, and acknowledgements.
- The project status ("early-stage / pre-alpha"), uncertainty, and limitations.
- Distinctions between confirmed and possible behavior, partial and complete
  support, and source analysis and runtime verification.

Do not turn "can" into "does," "candidate" into "confirmed," or an optional action
into a requirement. Keep the scope of words such as "all," "only," "never," and "up to."
Do not remove a qualification because it makes a sentence longer.

For example:

> Original: The web stacks the panes, without borders, in a splitter narrower than
> 42rem, as it does a row's views.
>
> Revised: When a splitter is narrower than 42rem, the web stacks its panes without
> borders. It stacks a row's views in the same way.

For substantive updates, change examples, values, claims, and qualifications when
the requested behavior or verified facts require it. Keep related documentation
consistent. Do not preserve obsolete information just to avoid a text change.
If a technical claim appears wrong, check the relevant code in `src/composeui/`,
the backend's renderer, or the tests. Make factual corrections explicit instead of
presenting them as wording-only edits.

## Editing workflow

1. Read the affected document and check `git status` and the current diff.
   Preserve unrelated work.
2. Decide which document owns the information. Read related sections before editing.
3. Make the requested change with the writing rules above. Avoid unrelated restructuring.
4. Compare the revised text with the original for technical meaning and qualifications.
5. Check contents lists, in-page links, heading anchors, and relative links between
   `README.md`, `docs/`, and `src/examples/`. When moving content, resolve relative
   paths from the new file's directory.
   Add, rename, or remove a page in `docs/_site/llms.txt` too.
6. For language-only changes, compare fenced code blocks and inline code with the
   original. Investigate every difference; preserve exact examples unless the task
   requires a change. Keep headings stable where practical: other sections link to them.
7. When a Python example changes, check each name against `composeui.__all__`. Run the example
   with `uv run python`, or `uv run pytest` for one that defines `test_` functions, in the
   scratchpad directory, as "Write a code example" says.
8. Run `git diff --check`. When you change a file of `docs/`, the README, or a docstring, run
   `make docs` and `tests/test_docs.py`, which checks the rules above that a script can.
   Run focused checks for changed commands or behavior if needed.
9. Report the changes and checks briefly. Do not claim checks that were not run.

Documentation-only changes do not require `make test` or `make check`, but they require
`make docs`.
Do not run installation or `make css` merely to check their wording.
Do not commit changes unless the user requests a commit. When documentation
belongs to a feature, commit it with that feature, as `AGENTS.md` describes under "Commits".
