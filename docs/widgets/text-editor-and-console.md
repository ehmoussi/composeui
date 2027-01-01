# Text editor and console

A text editor changes the text of a file, and a console shows the output of a process.

## Text editor

A `TextEditorView` is a box where the user edits the text of a file, for example a solver's
input file. On the web, the user changes a value in the file they uploaded, and doesn't upload
it again. To edit a file, read it into `text`. To give the file to a program, write `text` to it:

```python
from pathlib import Path

import composeui as cui


@cui.define_view
class StudyView(cui.MainView):
    upload: cui.FileUploadView = cui.child(
        cui.FileUploadView, extensions={"Command file": (".comm",)}
    )
    commands: cui.TextEditorView = cui.child(cui.TextEditorView, export_filename="study.comm")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.upload.uploaded.connect(self._edit_file)

    def _edit_file(self, file: cui.UploadedFile) -> None:
        self.commands.text = file.path.read_text(encoding="utf-8")
        self.commands.export_filename = file.name

    def write_input(self, folder: Path) -> None:
        (folder / "study.comm").write_text(self.commands.text, encoding="utf-8")
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The browser shows study commands in the editor](../images/guide/text-editor-web.png) | ![Qt shows the same study commands](../images/guide/text-editor-qt.png) | ![The editor shows the same study commands, in a terminal](../images/guide/text-editor-textual.png) |

- **The text as in a file.** The text shows in a fixed-width font, with the numbers of its
  lines on its left. A long line scrolls sideways rather than wrapping, also in a dialog, except
  on the web on a phone (see below).
- **The bar.** A bar above the text shows `export_filename` and the caret's line and column,
  "Line 4, column 12" (`texts["position"]`), to find the line that a solver's error names.
- **Indents.** Tab inserts four spaces. On Qt and Textual, Escape moves the focus out of the
  editor. On the web, Escape, then Tab, moves it out. In a dialog, that Escape keeps the dialog
  open, and the next one closes it.
- **Read only.** Set `is_read_only` to show a file that the user reads but doesn't change,
  such as a solver's output. The user still selects, copies, searches and saves the text, and
  Tab moves the focus out. `is_read_only` isn't saved with the study.
- **Study data.** `text` is saved, loaded, and reset with the study, as a text area's is. Its
  signals are a text area's: `text_changed`, `text_edited`, and `editing_finished`, which the
  editor emits when it loses the focus after a change.
- **Correct the text.** A callback of `text_edited` or `text_changed` can set `text`, for example
  to write it in capitals. The caret stays at its place. On Qt and Textual, Ctrl+Z undoes the
  correction together with what the user typed. It emits the signals again, so the callback
  corrects the restored text too.
- **Save or copy the text.** The user saves the text to a file, named `export_filename`
  (`text.txt` by default) at first, or copies the whole text. `export_text(path)` writes the
  text in UTF-8, and the status bar says so. On Qt and Textual, "Save as" calls it. On the web,
  the browser downloads the text, so `export_text` doesn't run and the status bar says nothing.
  `texts["save"]` and `texts["copy"]` name the controls, "Save as" and "Copy all" by default.
- **Height.** `height` sets the height of the text in pixels, such as
  `child(TextEditorView, height=600)`. Textual makes it a number of rows, of about 16 pixels each.
  Without a height, Qt and Textual give the text the height that the other views leave, and the
  web shows 24rem, which the user can resize. The web keeps at least 8rem. A study does not save
  the height. To give the editor the window's height on every backend, see
  [Fill the window's height](../user-guide/laying-out-views.md#fill-the-windows-height).
- **Enlarge.** With `can_enlarge=True`, the user enlarges the editor to the whole window to read
  or edit a long file, then puts it back. In the text, the first Escape keeps its role (see
  "Indents"), and a second Escape puts the editor back. In a read-only text, or in an empty
  search, one Escape puts it back. On Textual, the `f` key enlarges the editor from its Copy and
  Save buttons, or from a read-only text: the search and an editable text type it. See
  [Enlarge a view](../user-guide/laying-out-views.md#enlarge-a-view).
- **Search the text.** The user searches the text, as in a [console](#console): every match
  is highlighted, the current one darker, and the count says which one it is. Enter shows the
  next match, and the matches follow the user's edits.
- **Colors of the syntax.** With a `language`, the editor colors the text's syntax: comments,
  strings, numbers, keywords, built-in names, functions, and operators. `language` is the name
  of a [Pygments](https://pygments.org/languages/) lexer, such as `"python"` for a `.comm`
  file, or a lexer of the app's own. The `pyside6`, `tui` and `web` extras install Pygments. An
  unknown name raises `pygments.util.ClassNotFound` as soon as the app sets it. A text longer
  than 50 000 characters shows plain: the editor colors the whole text again after each edit,
  which then takes too long. A read-only text is colored once each time it is set, up to
  1 000 000 characters. A lexer for a format that Pygments doesn't know is a few lines,
  such as one for a Code_Aster `.export` file:

  ```python
  from pygments.lexer import RegexLexer
  from pygments.token import Keyword, Number, Text

  import composeui as cui


  class ExportLexer(RegexLexer):
      tokens = {
          "root": [
              (r"^[PFR]\b", Keyword),
              (r"\b\d+\b", Number),
              (r"\S+", Text),
              (r"\s+", Text),
          ]
      }


  export = cui.TextEditorView(
      text="P ncpus 2", export_filename="study.export", language=ExportLexer()
  )
  ```

What each backend shows:

- **Qt** shows a `QPlainTextEdit`. The current line's number is darker than the others. The bar
  holds a search field, a "Copy all" button, and a "Save as…" button, which opens a save
  dialog. A window opens with the focus in the text.
- **Textual** shows a `TextArea`. The bar is one row: a search field and the "Copy all" and
  "Save as…" buttons. Ctrl+F goes to the search field, Enter shows the next match, and Escape
  clears the field. The terminal must allow the copy.
- **The web** shows a `<textarea>` in a frame, which takes the focus ring as a whole. The
  search field's Shift+Enter shows the previous match. The colors come from the server after a
  pause in typing: until then, the text typed shows plain. The "Copy all" and "Save as" buttons
  copy and save the text that the field shows, an edit not sent yet included. To write to the
  clipboard, the web needs a secure page (HTTPS or `localhost`). On a phone, the long lines
  wrap on several rows, each line's number beside its first row. In a narrow frame, such as on
  a phone or in a dialog, the bar hides the caret's place and the buttons' labels.

## Console

A `ConsoleView` shows plain text that the app adds to as it comes, for example the output of a
solver that a [job](../user-guide/threads.md) runs. To show one message to the user, such as an
error, use a [log message](showing-results.md#log-message) instead.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The browser console shows Step 1 and Done](../images/guide/console-web.png) | ![The completed solver output shows Step 1 and Done](../images/guide/console-qt.png) | ![The terminal console shows the same solver output](../images/guide/console-textual.png) |

Call `append` with the new text, such as the output of a program that the job reports as its
progress (see [Run an external program](../user-guide/threads.md#run-an-external-program)):

```python
import sys

import composeui as cui

SOLVER = "print('Step 1'); print('50%', end='\\r'); print('Done')"


def run_solver(job: cui.Job[int, str], command: list[str]) -> int:
    return job.run_program(command, on_output=job.report_progress)


@cui.define_view
class SolverView(cui.MainView):
    output: cui.ConsoleView = cui.child(cui.ConsoleView, max_lines=5_000)

    def run(self) -> None:
        self.output.clear()
        job = self.jobs.start(run_solver, [sys.executable, "-c", SOLVER])
        job.progress.connect(self.output.append)


main_view = SolverView()
main_view.run()
main_view.jobs.wait()  # Only for a main view with no toolkit.
assert main_view.output.text == "Step 1\nDone\n"
```

- **Lines.** "\n" ends a line. "\r" starts the line again: the next text replaces it, as a
  terminal shows a progress line. "\r\n" ends the line. `job.run_program` keeps each "\r" of
  the output.
- **The last lines.** The view keeps the last `max_lines` lines (10,000 by default) and drops
  the oldest. `lines` holds them, and `last_line` the line being written. `line_count` counts
  the lines ended since the view was built, the dropped ones too.
- **Replace and clear.** `text` holds the lines, then the line being written. Set it to
  replace them, or call `clear`.
- **The text as it is.** The view never reads the text as markup: a tag shows as text.
- **Scrolling.** The view scrolls to its end as text comes. When the user scrolls up to read,
  it stays there, until the user scrolls back to the end. A change of the console's size, such as
  with the window's, does not change whether it follows its end.
- **Height.** `height` sets the height of the text in pixels, such as
  `child(ConsoleView, height=480)`. Textual makes it a number of rows, of about 16 pixels each.
  Without a height, Qt and Textual give the text the height that the other views leave, and the
  web shows about 22 lines. A study never saves the height. To give the console the window's
  height on every backend, see
  [Fill the window's height](../user-guide/laying-out-views.md#fill-the-windows-height).
- **Enlarge.** With `can_enlarge=True`, the user enlarges the console to the whole window to read
  a long text, then puts it back. The console goes on adding text meanwhile, and keeps its search.
  See [Enlarge a view](../user-guide/laying-out-views.md#enlarge-a-view).
- **Show a line.** `show_line(number, level)` scrolls to a line and marks it across the
  console, in the theme's color of `level`: a `LogType`, `INFO` by default. Use it for a button
  such as "Go to the error":

  ```python
  import composeui as cui

  output = cui.ConsoleView()
  output.append("Step 1\nERROR: no convergence\nStep 2\n")
  (line, _start, _end), *_others = cui.find_in_lines(output.lines, "error")
  output.show_line(output.first_line + line, cui.LogType.ERROR)
  assert output.mark == (1, cui.LogType.ERROR)
  ```

  - `number` counts the lines as `line_count` does. It goes from `first_line`, the oldest line
    kept, to `line_count`, the line being written. The line `first_line + i` is `lines[i]`.
    A line dropped already, or not written yet, raises `ValueError`.
  - The console then stops following its end, even when the line is in the last screen. It
    follows it again when the user scrolls back to the end.
  - The mark stays on its line as lines come. It goes when the line is dropped or the text is
    replaced. A new call moves it. `mark` holds the line and its level.
  - A session keeps the mark. The web scrolls to it again when the page loads again.
- **Show only some lines.** `line_filter` takes a line's text and tells whether the console
  shows the line, such as for a check box "Errors only". `None`, the default, shows all the
  lines:

  ```python
  import composeui as cui


  def is_error(line: str) -> bool:
      return line.startswith("ERROR")


  output = cui.ConsoleView(line_filter=is_error)
  output.append("Step 1\nERROR: no convergence\nStep 2\n")
  assert [output.lines[number - output.first_line] for number in output.shown_numbers] == [
      "ERROR: no convergence"
  ]
  output.line_filter = None  # All the lines again.
  assert output.text == "Step 1\nERROR: no convergence\nStep 2\n"
  ```

  - The view keeps the lines that the filter hides, within `max_lines`. `lines`, `text`, and
    `line_count` hold all the lines. When the filter changes, the console shows the lines kept
    again, through the new filter.
  - The filter decides when a line ends, and for the line being written.
    `shown_numbers` holds the numbers of the lines kept that the console shows.
  - Search and Copy all take the lines shown. The file saved takes the whole text.
  - A line that `show_line` marks and the filter hides shows its mark when the filter shows the
    line.
  - A study never saves the filter.
- **Not study data.** The text is the app's output: a study never saves, loads, or resets it.
  A session keeps it, with its colors, when it's saved and opened again (see
  [What a session keeps](../user-guide/saving-and-loading-state.md#what-a-session-keeps)).
- **Save or copy the output.** The user saves the text to a file, named `export_filename`
  (`output.txt` by default) at first, or copies the text shown to the clipboard. In code,
  `export_text(path)` writes it in UTF-8. The status bar says when it's saved, and a notification
  why it can't be.
  `texts["save"]` and `texts["copy"]` name the controls, "Save output" and "Copy all" by
  default.
- **Search the output.** The user searches the text: plain text, in any case. Every match is
  highlighted, the current one darker, and the count says which one it is: "2 of 5", or "No
  match" (`texts["matches"]` and `texts["no_match"]`). Typing shows the first match, and
  Enter the next. New lines keep the current match, or the next one if it went with the
  oldest lines. `find_in_lines` finds the matches as the search does.
- **Colors.** The view removes the escape sequences of a terminal from the text, such as
  the ANSI codes that color a solver's output: the text reads, searches, copies, and saves
  as plain text. With `ansi_colors`, the view shows the colors and the bold, italic, and
  underlined text that those codes ask for: 16, 256, or 24-bit colors. `line_styles` and
  `last_line_styles` give each line's styled parts, as `TextStyle`s.

  ```python
  import composeui as cui

  output = cui.ConsoleView(ansi_colors=True)
  output.append("\x1b[1;31mFAILED\x1b[0m test_beam\n")
  assert output.text == "FAILED test_beam\n"  # the codes are gone from the text
  assert output.line_styles[0] == ((0, 6, cui.TextStyle(foreground="#cd3131", is_bold=True)),)
  ```

The user selects and copies the text on each backend. What each backend shows:

- **Qt** shows a read-only `QPlainTextEdit` in a fixed-width font, and wraps a long line.
  - A "Save output…" button above the text opens a save dialog.
  - A "Copy all" button copies the text.
  - A search field above the text finds the matches. Shift+Enter shows the previous match, and
    Escape clears the field.
- **Textual** shows a `Log`, and scrolls sideways for a long line.
  - The key `s` saves the text. The footer shows the key while the console has the focus.
  - The key `c` copies the text through the terminal, which must allow it.
  - `/` shows a search field, and Escape hides it. `n` and `N` show the next and the previous
    match.
- **The web** shows a box of preformatted text, and wraps a long line. A change sends only the
  new lines.
  - While a job appends output, the new lines show at each request of the page, 0.3 s apart at most
    by default (see
    [Show a run sooner on the web](../user-guide/tasks.md#show-a-run-sooner-on-the-web)).
  - A "Save output" link above the text downloads it.
  - A "Copy all" button copies the text. After a successful copy, it briefly shows "Copied"
    (`texts["copied"]`). To write to the clipboard, the web needs a secure page (HTTPS or
    `localhost`). If the clipboard is unavailable, the button selects the text for Ctrl+C.
    It also selects the text if the clipboard refuses the copy while the button has focus.
  - A search field above the text finds the matches. Shift+Enter shows the previous match.
