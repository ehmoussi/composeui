"""Check an app's catalogs against the text its code translates.

Run it on the app's main view. It fails on text a catalog misses, on a translation whose
``{placeholders}`` differ from the text's, and on one whose formats can't write a value that
the text's can, or leave out a part of it. It lists the entries no code uses::

    python -m composeui.core.translationcheck myapp:AppMainView

``composeui translations`` runs it too, and also takes the main view's file, such as
``app.py``.

With ``--write fr``, it first adds the text ``fr.json`` misses to it, translated as "" for a
translator to fill. Until then, the text shows as written. With ``--strict``, it also fails
on the entries no code uses.

The text is found two ways: the string literals passed to ``tr`` or ``T`` (or set in a
``SqliteTable``'s ``refusals``) in the source of every view of the main view and in the
app's modules that they import, and the text the views translate as they show it, which
finds text ``tr`` gets from a variable, e.g. an enum's. The app's modules are those of the
main view's package, and those outside a package beside the main view's module.
"""

from __future__ import annotations

import argparse
import ast
import datetime
import importlib
import importlib.util
import inspect
import json
import re
import string
import sys
from collections.abc import Set as AbstractSet
from decimal import Decimal
from importlib.machinery import PathFinder
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Optional

import attrs
from typing_extensions import override

from composeui.core._files import partial_path
from composeui.core._views.base import _retranslate
from composeui.core._views.files import _publish
from composeui.core.translation import CATALOGS_DIR, load_catalog
from composeui.core.view import MainView

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence

    from composeui.core.view import View

__all__ = ["CatalogReport", "check_main_view", "main", "placeholders"]


@attrs.define
class CatalogReport:
    """What a catalog lacks, or has too much of, for the text of the code."""

    path: Path
    #: text no catalog translates, or as "": it shows as written in the code
    missing: list[str] = attrs.Factory(list)
    #: text and translation whose ``{placeholders}`` differ, or whose formats can't write the same
    #: values as fully: formatting it fails or shows something else
    mismatched: list[tuple[str, str]] = attrs.Factory(list)
    #: entries for text the code doesn't translate, or no longer
    unused: list[str] = attrs.Factory(list)

    @property
    def is_ok(self) -> bool:
        """Tell whether every text is translated, with its placeholders and formats that work."""
        return not self.missing and not self.mismatched

    @property
    def is_complete(self) -> bool:
        """Tell whether the catalog is ok and has no unused entries either."""
        return self.is_ok and not self.unused

    @override
    def __str__(self) -> str:
        lines = [
            f"{self.path}: {len(self.missing)} missing, {len(self.mismatched)} with other "
            f"placeholders or formats, {len(self.unused)} unused"
        ]
        lines.extend(f"  missing: {text!r}" for text in self.missing)
        lines.extend(
            f"  other placeholders or formats: {text!r} -> {translation!r}"
            for text, translation in self.mismatched
        )
        lines.extend(f"  unused: {text!r}" for text in self.unused)
        return "\n".join(lines)


def find_texts(paths: Iterable[Path]) -> set[str]:
    """Find the text the code in `paths` translates: `_TEXT_CALLS` literals, `_TEXT_DICTS`."""
    texts: set[str] = set()
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            texts.update(_literal_texts(node))
    return texts


#: what translates the text it's called with: a view's `tr`, and `T` declaring it
_TEXT_CALLS = ("tr", "T")
#: class variables whose dict values are text to translate: a `SqliteTable`'s refusals
#: (`View.refusing` translates them)
_TEXT_DICTS = ("refusals",)


def _literal_texts(node: ast.AST) -> Iterator[str]:
    if isinstance(node, ast.Call) and node.args:
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if name in _TEXT_CALLS:
            yield from _strings([node.args[0]])
    elif isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Dict):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if any(getattr(target, "id", None) in _TEXT_DICTS for target in targets):
            yield from _strings(node.value.values)


def _strings(nodes: Iterable[ast.expr | None]) -> Iterator[str]:
    for node in nodes:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value


def shown_texts(main_view: MainView) -> set[str]:
    """Find the text `main_view`'s views translate to show it, retranslating them."""
    texts: set[str] = set()

    def record(text: str) -> str:
        texts.add(text)
        return text

    _retranslate(main_view, record)
    return texts


def _views(view: View) -> Iterator[View]:
    yield view
    for child in view.children_views:
        yield from _views(child)


def source_paths(main_view: MainView) -> set[Path]:
    """Get the source files of `main_view`'s view classes, their base classes, and imports.

    The imports are the app's modules that these files import, directly or not: text declared
    with ``T`` in a module without a view, such as an error's message, is the app's too.
    """
    is_app_module = _app_modules(type(main_view).__module__)
    names = {cls.__module__ for view in _views(main_view) for cls in type(view).__mro__}
    to_read = list(names)
    paths: set[Path] = set()
    while to_read:
        name = to_read.pop()
        file = _module_file(name)
        if file is None:
            continue
        paths.add(file)
        if is_app_module(name):
            imported = {
                prefix
                for imported in _imported_names(file, name)
                for prefix in _prefixes(imported)
                if is_app_module(prefix)
            }
            to_read.extend(imported - names)
            names |= imported
    return paths


def _app_modules(home: str) -> Callable[[str], bool]:
    """Get what tells whether a module is of the app whose main view is in the module `home`.

    The modules of its package, and the modules outside a package beside `home`, as an app
    made of ``app.py`` and ``dialogs.py`` has. The name alone can't tell these from the
    installed ones: ``dialogs`` and ``numpy`` are both outside a package.
    """
    package = home.partition(".")[0]
    file = _module_file(home)
    folder = None if file is None else file.parent

    def is_app_module(name: str) -> bool:
        if name.partition(".")[0] == package:
            return True
        file = _module_file(name)
        return file is not None and file.parent == folder

    return is_app_module


def _module_file(name: str) -> Path | None:
    """Get the source file of the module `name`, or `None` if `name` isn't a module.

    A module not imported yet, such as one the app imports only in a function, is looked for
    in its package's folders: `importlib.util.find_spec` would import its package, which runs
    it, and a module imported late can need what the check lacks, such as a backend.
    """
    file = None
    folders: Sequence[str] | None = sys.path  # where the package so far looks for its modules
    for prefix in _prefixes(name):
        module = sys.modules.get(prefix)
        if module is not None:
            file, folders = getattr(module, "__file__", None), getattr(module, "__path__", None)
        else:
            spec = None if folders is None else PathFinder.find_spec(prefix, folders)
            if spec is None:  # a name of a module, such as a class
                return None
            file, folders = spec.origin, spec.submodule_search_locations
    return Path(file) if file is not None and file.endswith(".py") else None


def _imported_names(file: Path, name: str) -> Iterator[str]:
    """Yield what the module `name`, in `file`, imports: modules, or names from modules."""
    package = name if file.name == "__init__.py" else name.rpartition(".")[0]
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"), filename=str(file))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = importlib.util.resolve_name("." * node.level + (node.module or ""), package)
            yield module
            yield from (f"{module}.{alias.name}" for alias in node.names if alias.name != "*")


def _prefixes(name: str) -> Iterator[str]:
    """Yield `name` and the packages it is in, which importing it imports too."""
    parts = name.split(".")
    for end in range(1, len(parts) + 1):
        yield ".".join(parts[:end])


def placeholders(text: str) -> set[str] | None:
    """Get the values `text` formats, or `None` if it isn't a valid format.

    A value by its name, or its position: ``{}`` numbered as `str.format` numbers it, so
    ``"{}{}"`` formats ``{"0", "1"}``, as ``"{0}{1}"`` does. ``{name.real}`` formats
    `name`, and so does a field in another's format, such as ``{count:{width}}``'s.
    """
    fields = _read_fields(text)
    return None if fields is None else _names(fields.formats)


@attrs.frozen
class _Fields:
    """The fields of a text, as `str.format` reads them."""

    #: the conversions and formats of each field: ``{"name": {("r", ">9")}}`` for ``{name!r:>9}``
    formats: dict[str, set[tuple[str | None, str]]]
    #: the text once formatted, with "1" for each value: ``{{n}}`` is ``{n}``, a field if the app
    #: formats it again
    formatted: str


#: what follows the name of a field: `.real`, `[0]`
_FIELD_PATH = re.compile(r"(\.[^.\[]+|\[[^\]]+\])*")


def _names(fields: Iterable[str]) -> set[str]:
    return {re.split(r"[.\[]", field, maxsplit=1)[0] for field in fields}


def _read_fields(text: str) -> _Fields | None:
    """Read the fields of `text`, or get `None` if it isn't a valid format."""
    formats: dict[str, set[tuple[str | None, str]]] = {}
    automatic = 0  # the `{}` fields so far
    manual = False

    def read(text: str, *, is_format: bool = False) -> str:
        nonlocal automatic, manual
        formatted = ""
        for literal, field, spec, conversion in string.Formatter().parse(text):
            formatted += literal
            if field is None:
                continue
            (name,) = _names([field])
            if (
                (is_format and spec)  # `{a:{b:{c}}}`
                or conversion not in (None, "r", "s", "a")
                or not _FIELD_PATH.fullmatch(field[len(name) :])  # `{a..b}`
            ):
                raise ValueError(text)
            if name == "":
                field, automatic = f"{automatic}{field}", automatic + 1  # noqa: PLW2901 (numbered)
            elif name.isdigit():
                manual = True
            shown_as = (conversion, read(spec or "", is_format=True))
            formats.setdefault(field, set()).add(shown_as)
            formatted += "1"
        return formatted

    try:
        formatted = read(text)
    except ValueError:
        return None
    # both, `str.format` refuses: "cannot switch from automatic field numbering to manual"
    return None if automatic > 0 and manual else _Fields(formats, formatted)


def _is_formatted_alike(text: str, translation: str) -> bool:
    """Tell whether `translation` formats the values of `text`, and any that `text` can write."""
    fields, translated = _read_fields(text), _read_fields(translation)
    if fields is None or translated is None:
        return fields is translated
    while _names(fields.formats) == _names(translated.formats) and all(
        # a field that the text doesn't have, such as `{name.real}`: any value
        _writes_alike(formats, fields.formats.get(field, {(None, "")}))
        for field, formats in translated.formats.items()
    ):
        # `{{n}}`: a field of the text formatted again
        fields = _read_fields(fields.formatted)
        if fields is None or not fields.formats:
            return True  # braces to show, or none
        translated = _read_fields(translated.formatted)
        if translated is None:
            return False
    return False


#: values to try the formats with: what a format doesn't tell from another shows on one of them
_EXAMPLES: tuple[int | float | Decimal | str, ...] = (
    65,  # a character's number, for "c"
    123_456_789_012_345,
    1000 / 3,
    Decimal("1234.56789"),
    (string.ascii_letters + "é") * 200,  # longer than each format that is tried
)

_DAY = frozenset({"century", "year", "month", "day"})
_TIME = frozenset({"half of the day", "hour", "minute", "second"})
#: the parts of a date that each directive of `strftime` shows. Read from the format, not from a
#: date that it writes: a locale can have no "%p", and a day of the week changes with each part
_DATE_PARTS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        **dict.fromkeys("YG", frozenset({"century", "year"})),
        **dict.fromkeys("yg", frozenset({"year"})),
        **dict.fromkeys("mbBh", frozenset({"month"})),
        **dict.fromkeys("de", frozenset({"day"})),
        "j": frozenset({"month", "day"}),
        **dict.fromkeys("aAuw", frozenset({"day of the week"})),
        **dict.fromkeys("Hk", frozenset({"half of the day", "hour"})),
        **dict.fromkeys("Il", frozenset({"hour"})),
        **dict.fromkeys("pP", frozenset({"half of the day"})),
        "M": frozenset({"minute"}),
        "S": frozenset({"second"}),
        "R": _TIME - {"second"},
        **dict.fromkeys("XTr", _TIME),
        "F": _DAY,
        **dict.fromkeys("xD", _DAY - {"century"}),  # "%x" unless the app sets a locale
        "C": frozenset({"century"}),
        "c": _DAY | _TIME | {"day of the week"},
        "s": _DAY | _TIME,
        **dict.fromkeys("zZ", frozenset({"time zone"})),
        **dict.fromkeys("nt%", frozenset()),
    }
)
#: a directive of `strftime`, such as "%d", or "%-d" on Linux
_DIRECTIVE = re.compile(r"%[-_0^#:\d]*[EO]?([a-zA-Z%])")

_Formats = AbstractSet[tuple[Optional[str], str]]


def _writes_alike(formats: _Formats, text_formats: _Formats) -> bool:
    """Tell whether `formats` write each value that `text_formats` can, and as much of it.

    The digits of a number, the letters of a word, the parts of a date: a language can have its
    own separators, padding and order, but must not leave out a part of the value.
    """
    if formats == text_formats:
        return True
    if any(re.search(r"\d{5}", spec) for _, spec in formats | text_formats):
        return False  # a width that takes all the memory
    parts = _date_parts(text_formats)
    return (parts is None or _date_parts(formats) == parts) and all(
        in_text is None or _written(value, formats) == in_text
        for value, in_text in ((value, _written(value, text_formats)) for value in _EXAMPLES)
    )


def _written(value: float | Decimal | str, formats: _Formats) -> set[str] | None:
    """Get what each of `formats` shows of `value`, or `None` if one can't write it."""
    shown: set[str] = set()
    for conversion, spec in formats:
        try:
            text = _format(value, conversion, spec)
        except (ValueError, OverflowError):  # no character has such a number: "c"
            return None
        if isinstance(value, str):
            shown.add("".join(filter(str.isalpha, text)))
        else:
            digits = "".join(filter(str.isdigit, text)).lstrip("0")
            # 0.25 and 25% have the same digits; "c" writes none
            shown.add(f"{digits or text.strip()}{'%' * text.count('%')}")
    return shown


def _date_parts(formats: _Formats) -> set[str] | None:
    """Get the parts of a date that `formats` show together, or `None` if one isn't a date's."""
    date = datetime.datetime(2026, 1, 2, tzinfo=datetime.timezone.utc)
    parts: set[str] = set()
    for conversion, spec in formats:
        if conversion or not spec:
            parts |= _DAY | _TIME
            continue
        directives = _DIRECTIVE.findall(spec)
        if not directives:  # a date shows ".1f" as it is
            return None
        try:
            _format(date, conversion, spec)
        except ValueError:  # windows only: it has no "%-d"
            return None
        for directive in directives:
            parts |= _DATE_PARTS.get(directive, {f"%{directive}"})
    return parts


def _format(value: object, conversion: str | None, spec: str) -> str:
    return format(string.Formatter().convert_field(value, conversion), spec)


def check_catalog(
    path: Path, texts: set[str], catalog: dict[str, str], others: Sequence[dict[str, str]] = ()
) -> CatalogReport:
    """Check the catalog at `path` (`catalog`) against `texts`.

    `others` are the catalogs it falls back on, e.g. ComposeUI's: their text isn't missing.
    """
    report = CatalogReport(path)
    report.missing = sorted(texts - _translated(catalog, *others))
    report.unused = sorted(set(catalog) - texts)
    report.mismatched = [
        (text, translation)
        for text, translation in catalog.items()
        if translation != "" and not _is_formatted_alike(text, translation)
    ]
    return report


def _translated(*catalogs: dict[str, str]) -> set[str]:
    return {text for catalog in catalogs for text, translation in catalog.items() if translation}


def _app_texts(main_view_class: type[MainView]) -> tuple[Path, set[str]]:
    """Get the directory of the app's catalogs and the text its code translates."""
    directory = main_view_class.translations_dir
    if directory is None:
        msg = f"{main_view_class.__name__} sets no translations_dir"
        raise ValueError(msg)
    main_view = main_view_class()
    return directory, find_texts(source_paths(main_view)) | shown_texts(main_view)


def write_catalog(main_view_class: type[MainView], language: str) -> tuple[Path, list[str]]:
    """Add the text `language`'s catalog misses to it, translated as "" for a translator.

    Its entries are kept, unused ones too. A regional language's new catalog ("fr-CA")
    starts from its base language's: it replaces it. Text ComposeUI's catalog translates
    isn't added: the app's catalog only has it to translate it otherwise.
    A failure leaves the catalog as it was. Return the catalog's path and the text added.
    """
    directory, texts = _app_texts(main_view_class)
    catalog = load_catalog(directory, language)
    added = sorted(texts - set(catalog) - _translated(load_catalog(CATALOGS_DIR, language)))
    catalog.update(dict.fromkeys(added, ""))
    path = directory / f"{language}.json"
    directory.mkdir(parents=True, exist_ok=True)
    # beside it, then over it: a failed write leaves the translator's catalog as it was
    with partial_path(path) as partial:
        partial.write_text(
            json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        _publish(partial, path)
    return path, added


def check_main_view(main_view_class: type[MainView]) -> list[CatalogReport]:
    """Check each catalog in `main_view_class.translations_dir` against the app's text."""
    directory, texts = _app_texts(main_view_class)
    reports = []
    for path in sorted(directory.glob("*.json")):
        language = path.stem
        reports.append(
            check_catalog(
                path,
                texts,
                load_catalog(directory, language),
                [load_catalog(CATALOGS_DIR, language)],
            )
        )
    return reports


def main_view_class_of(spec: str) -> type[MainView]:
    """Import the `MainView` class that `spec` names as module:Class."""
    module_name, _, class_name = spec.partition(":")
    # an empty or a relative name, which `import_module` refuses with another error
    if not all(part.isidentifier() for part in module_name.split(".")):
        msg = f"{spec} names no module: expected module:MainViewClass"
        raise argparse.ArgumentTypeError(msg)
    try:
        module = importlib.import_module(module_name)
    except ImportError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    cls = getattr(module, class_name, None)
    if not (inspect.isclass(cls) and issubclass(cls, MainView)):
        msg = f"{spec} isn't a MainView class: expected module:MainViewClass"
        raise argparse.ArgumentTypeError(msg)
    return cls


def main(argv: Sequence[str] | None = None) -> int:
    """Print a report for each catalog of a main view; 1 if one isn't ok (complete), else 0."""
    parser = argparse.ArgumentParser(
        prog="python -m composeui.core.translationcheck", description=__doc__.splitlines()[0]
    )
    parser.add_argument(
        "main_view", type=main_view_class_of, help="the app's main view, as module:Class"
    )
    add_options(parser)
    args = parser.parse_args(argv)
    return check_and_report(args.main_view, args.write, strict=args.strict)


def add_options(parser: argparse.ArgumentParser) -> None:
    """Add the check's options, which ``composeui translations`` has too."""
    parser.add_argument(
        "--write",
        action="append",
        default=[],
        metavar="LANGUAGE",
        help='first add the text to translate to LANGUAGE\'s catalog, translated as ""',
    )
    parser.add_argument("--strict", action="store_true", help="also fail on unused entries")


def check_and_report(
    main_view_class: type[MainView], languages: Sequence[str], *, strict: bool
) -> int:
    """Write the catalogs of `languages`, print the reports, and give the exit status."""
    for language in languages:
        path, added = write_catalog(main_view_class, language)
        print(f"{path}: {len(added)} entries added to translate")  # noqa: T201 (the command's output)
    reports = check_main_view(main_view_class)
    for report in reports:
        print(report)  # noqa: T201 (the command's output)
    if not reports:
        print(f"no catalog in {main_view_class.translations_dir}")  # noqa: T201 (the command's output)
    if strict:
        return 0 if all(report.is_complete for report in reports) else 1
    return 0 if all(report.is_ok for report in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
