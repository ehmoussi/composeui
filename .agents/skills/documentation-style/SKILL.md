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
| `.agents/skills/*/SKILL.md` | Coding agents | The rules of one subject or a focused workflow, such as `test-audit`; a long table or a part that few tasks need goes in a file beside `SKILL.md`, which `tests/test_docs.py` limits to 20,000 characters |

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

`make docs` builds the site with Sphinx and MyST, and any warning fails it, in CI too.
Read [The documentation site](site.md) before you add, move or rename a page, a heading, a module
or a view, or link to the site by its address. Two rules hold for each edit:

- **Links between the repo's files are relative Markdown links**, as GitHub reads them, to a `#`,
  `##` or `###` heading only. Don't write GitHub URLs by hand.
- **Docstrings are reStructuredText.** In a docstring, single backticks link to the
  Python name they hold (`default_role = "py:obj"`), and `#:` comments document fields.
  Do not put Markdown or MyST syntax in a docstring.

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

When the feature is a new widget, [The documentation site](site.md#a-new-widget) lists what else to
change, such as its card in the widget gallery and the site's `llms.txt`.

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

Read [Code examples](code-examples.md) before you write or change a Python block: it says how
`tests/test_docs.py` runs a block and reads the results in its comments. In short:

- **Make each example run.** Define every name in an example that defines a view. Before you commit
  a fragment, run it in the scratchpad with the code that it needs.
- **Run what the text says, not only the definitions**, such as what a click does.
- **Show a result as a literal at the end of its line**, such as `print(names)  # ['Ada']`.

## Document an example app

Read [Example apps](example-apps.md) before you add or change an app of `src/examples/`, or the
README's quickstart: it gives the content of the app's section, and the lists and screenshots to
change with it.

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
  Use the backend names Qt, Textual, and the web. A table with a column per backend puts the
  web first, then Qt, then Textual.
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
