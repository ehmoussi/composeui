# Campaign explorer with ComposeUI (web backend, 0.7.0)

**Design.** Python only, one process, as ComposeUI asks. `views.py` places the views, `explorer.py`
holds what a page does, `runs.py` filters and sorts, `charts.py` makes the series, `decisions.py` is
the shared database. The filters, the sort and the histograms run **on the server**, with NumPy.

**What is sent.** Each gesture is a post; the answer holds the views that changed.

| Gesture | Sent back |
| --- | --- |
| Drag of a handle, one post at a time, the last value always; selection, on release; reset | points shown, histograms, rows in view, texts: at most 48 KB at 5,000 runs, 380 KB at 50,000 |
| A row, a decision, "Undo" | both charts of points whole, rows in view, texts; the curve for a row |
| A sort, a scroll | the rows in view |

**A colleague's decision** is a row of `decisions.sqlite` in `DATA`; each page asks for changes every
2 seconds. "Undo" compares the identifier of the run's last change.

**Levels.** 1: charts (`ChartView`), table (`SourceTableView`), buttons, shared data, link, CSV. 2, in
`live_controls/`, HTML with htmx attributes and CSS, no JavaScript: the range sliders. ComposeUI's
report a drag once the handle rests for 150 ms. Their renderer uses names of `webrenderer` and
`markup`: the technical guide documents them, but says that they are not in the API. 3, left out:
hover and the keys of the table. No chart reports a hover, shortcuts need Ctrl or Alt, and a package
cannot add a script.

**What does not meet the text**
- No hover: a **click** near a mark points at its run (and removes the rectangle). "Pointed run" fails.
- ↓ ↑ K R U, Ctrl+Z, Ctrl+Shift+Z do nothing. "Keyboard" and "Undo", also on Far, fail only for this.
- ComposeUI does not tell the size of a plot. The 10 pixels of a click are exact in a window of 1440
  pixels, and stretch with a wider one, as do the marks of the current and pointed run.

**Features.** The link holds the filters and the campaign. Parallel axes: left out, a series per run
is too much for a chart. Cut connection: absent, decisions made meanwhile are lost.

**Restart.** `session_folder` saves the sessions at a clean stop. A page left open gets back its
filters, selections, current run and steps. Until its first gesture, it no longer follows the team;
that gesture is lost, and a message to close says so. A crash loses all but the decisions and the address.

**Sessions.** `session_per_tab=True`; `session_ttl` (1 hour) and `session_idle` (None) are at their
default. An open page keeps its session (`keeps_live`). A closed one stays in memory for an hour.

**The style sheet** relies on markup that ComposeUI does not promise to keep: `th`, `td`, `tr`,
`th button`, direct children, rows found by `:has`, and the theme variable that outlines the dots.

**Documentation followed:** Laying out views, The app's look, SQLite model, Saving and loading state,
Charts, Large tables, Serving the app, Extend ComposeUI, The web backend.
