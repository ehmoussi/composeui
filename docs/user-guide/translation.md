# Translating the app

Write the app's text in one language in the code, and translate it from JSON catalogs. Each
language has one `<language>.json` file, which maps each text to its translation:

```json
{"Radius": "Rayon", "Main Pipe": "Conduite principale"}
```

Declare the text that a view shows with `T`, where the class of the view declares it. Or
set the text through the `tr` of a view once the view is built. Point the main view at the
folder of the catalogs:

```python
from pathlib import Path

import composeui as cui


@cui.define_view
class PipeDimensionView(cui.GroupFormView):
    radius: cui.FormFloatInputView = cui.child(cui.FormFloatInputView, label=cui.T("Radius"))

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = self.tr("Main Pipe")


@cui.define_view
class PipeMainView(cui.MainView):
    app_title = cui.T("Pipe Form")
    translations_dir = Path(__file__).parent / "locales"

    dimension: PipeDimensionView = cui.child(PipeDimensionView)
```

`tr` returns the translation as a `str` that remembers the text as written. `T` is the
same, but the text is translated once a view keeps it and the main view sets a language.

`main_view.set_language("fr")`, or `--language fr` on the command line, changes the
language. Every view field that keeps such text is then translated again: a label or a
title, a status or validator message, the headers and rows of a table, the labels of a
choice (the keys of `values`). Because the views are reactive, every backend shows the new
text at once. On the web, each session has its own language, and the `<html lang>` of the
page follows it.

Until the language changes, `language` is the app's `source_language` (`"en"`, unless a
main view says otherwise). A regional language (`fr-CA`) falls back on the catalog of its
base language (`fr.json`). Text that no catalog translates shows as written.

- **Formatted text follows too.** `self.tr("Picked {color}").format(color=self.tr("Red"))`
  is formatted again in the new language, and its translated arguments are translated too. So is
  text formatted twice, such as `self.tr("{what}: {{n}}").format(what=name).format(n=3)`. The
  second `format` also reads the braces of `name`, as with a `str`. `tr` takes a text already
  formatted too, such as one declared with `T`, and translates it at once.
- **Joined text follows too, with `join_text`** (from `composeui.core.view`).
  `join_text(" · ", [self.tr("Inputs: {n}").format(n=1), self.tr("Mesh ready")])` joins the
  parts again in the new language. `" · ".join(...)` gives a `str` that stays in its language.
  Format each part before joining them: formatting the joined text raises a `TypeError`.
- **Text set without `tr` stays as it is,** and so does text made from a translation
  (`self.tr("Name") + ":"`, an f-string, `str.join`). For text that a view builds from other
  text, override `retranslate`. It runs once when the view is built, then on each change of
  language, once the text is translated.
- **The cells of a `SourceTableView` and a `RecordTableView` show the text of their records.**
  Their headers and filters follow the language, but a record keeps the text that it was built
  with. To translate the cells, give the table new records in `retranslate`, for example
  `self.source.records = [...]` for a `ListSource`. The search, the filters, and the sort then
  use the text shown. A `SourceTableView` reads its source again on each change of language, so
  a source that translates its text as it is read needs no new records.
- **A choice keeps its value.** The value stays selected when its labels change. A
  [study](core-concepts.md#studies) saves it by a key that no language changes: the name of an
  enum member, a string value itself, else its position.
- **The titles follow too.** The `title` of the main view, from the `app_title` of its
  class, follows the language when it is declared with `T`. It is the title of the window
  on Qt, of the app in Textual, and the header and `<title>` of the page on the web. The
  `page_title` of a page follows the language too.
- **ComposeUI translates its own text** (the File menu, the OK and Cancel of a dialog, the
  web header's Theme menu) from its own catalogs. The app's catalog wins over them.
- **A `LanguageMenu` field of the main view lets the user switch:**
  `language_menu: cui.LanguageMenu = cui.child(cui.LanguageMenu)`. It offers `source_language` and a
  language per catalog in `translations_dir`, each named in itself ("Français"). It keeps
  the language shown checked, and it is not study data. A language that it cannot name shows
  its code. Name it in a subclass: `names = {**LanguageMenu.names, "eo": "Esperanto"}`.

| Qt | Web |
| --- | --- |
| ![The menu offers English and Français with English selected](../images/widgets/LanguageMenu-qt.png) | ![The browser menu offers the two languages by name](../images/widgets/LanguageMenu-web.png) |

[`src/examples/earthquakes/application.py`](../../src/examples/earthquakes/application.py) is
translated into French. Start it with
`uv run python -m examples.earthquakes.application --backend qt --language fr`, or switch from its
Language menu. Its first start downloads the catalogue of earthquakes (see
[Earthquake sequences](../examples-guide.md#earthquake-sequences)).

## Checking the catalogs

Check the app's catalogs against its code, for example in CI. Give `composeui translations` the
file of the main view, or its module and class:

```bash
uv run composeui translations app.py                           # the one MainView class of app.py
uv run composeui translations examples.earthquakes.application:EarthquakesApplication   # module:Class
```

The command imports the file as a module, not as `__main__`. So a `run` call under
`if __name__ == "__main__":` does not start the app. A file that calls `run` without this
condition starts the app: add the condition. When the file defines several `MainView` classes,
give the module and class. The command finds the module in the current folder, as `python -m`
does. `python -m composeui.core.translationcheck` takes the same module and class, and the
same options.

The check fails:

- on text that a catalog misses, because the text would show as written;
- on a translation whose `{placeholders}` differ from those of the text, because formatting
  it would fail, or leave out a value. The check reads the placeholders as `str.format`
  does: `{}` by its position, and `{name.real}` as `name`. In the app, a text whose
  translation can't be formatted shows as written in the code, and the log names the translation.
  For a text formatted twice, the log names only the first of the translations with the same error.

It also lists the entries that no code uses any more. With `--strict`, it fails on them too,
for example in the app's CI, so that old entries don't pile up:

```bash
uv run composeui translations examples.earthquakes.application:EarthquakesApplication --strict
```

The text that it checks has two parts:

- The literals passed to `tr` or `T` in the source of the views, and in the app's modules
  that this source imports, directly or not. A module without a view counts too, for example
  one that raises an error with a message made with `T`.
- The text that the views translate as they are built. This part finds the text that `tr`
  gets from a variable, for example the values of an enum.

The app's modules are the modules of the main view's package. When the main view is in a
module outside a package, such as `app.py`, they are the modules beside it, such as
`dialogs.py`. Installed modules are not the app's, even when the app imports them.

The check reads only the modules that the app imports. It doesn't read another module, even
in the same package, such as the module of another app. It reads the source of a module that
the app imports only in a function, but doesn't run it.

To start or complete a catalog, `--write fr` first adds the text that `fr.json` misses to the
catalog, translated as `""` for a translator to fill. It creates the file if needed:

```bash
uv run composeui translations examples.earthquakes.application:EarthquakesApplication --write fr
```

- The existing entries are kept. A write that fails leaves the catalog as it was.
- A translation left empty counts as missing, and the text shows as written.
- `--write` does not add text that the catalog of ComposeUI translates in that language (the
  File menu, OK, and so on).
- A new regional catalog (`fr-CA`) starts from the catalog of its base language.
