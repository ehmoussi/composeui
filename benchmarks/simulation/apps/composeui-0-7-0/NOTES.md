# Heat sink study with ComposeUI 0.7.0 (web backend)

The app was written for ComposeUI 0.6.0. These notes date from then.

**Files.** `study.py`: the study, its checks, its CSV file, and the job that computes it; it knows
no view. `worker.py`: the program that computes the points. `app.py`: the views. All is Python: no
JavaScript, no CSS, no file that a tool wrote, except `requirements.txt` (`uv pip freeze`).
`setup.sh` needs `uv`.

**Design.** A bar (buttons, status, progress) stays above three tabs: Form, Results, Points. The
drawing is a `DrawingView`, which the page shows as SVG. `StudyRunner` holds the study and the
outcomes of its first points. Reactive methods write the status, the summary, the chart, and the
table from them.

**Where the computation runs.** Each study runs in a process of its own. A `Task` starts it with
`job.run_process`, the documented way to run a solver, and reads a line of JSON per point. The job
reports the points once a second. Stop ends the process at once: the point that it computes is lost,
and Continue computes it again. The number of studies at once has no limit. On a machine with fewer
cores than users, add `JobSlots` ("A limit on the jobs that run at once").

**The server.** `run.sh` starts one process, with `cui.run`, which starts uvicorn. The documentation
allows one process only, as the sessions live in its memory. The settings are the defaults. The
framework sends no usage statistics. The page
gets no push: it asks for the changes each 300 ms while a study runs.

**The table.** `SourceTableView` sends only the rows near those that the user sees, and sorts on the
server. Its CSV export has the column titles and the order shown, so "Download CSV" is a
`DownloadView`.

**Reload and close.** A browser has one session, which its tabs share. A reload shows the same form
and the same study, which goes on. It also goes on once the page is closed. The session ends after an
hour without a request. A restart of the server loses the sessions.

**Pages followed.** Building views, Laying out views, Forms, Reactive methods, Running work in threads,
Tasks, Charts, A large table, Showing results (Drawing), Download, Tabs, Serving the app to other users.
`user-guide/forms.html` and others point to an example of the same subject; it was not opened.

**What was hard or missing.**

- A view field of data, such as the study, raises `MissingRefreshAttributeFunctionError` when it
  changes on a rendered page, also in a main view, unless it has `on_setattr=attrs.setters.NO_OP`.
  Only an example of "A large table" shows it. With `NO_OP`, a new list stays a plain one: `+=`
  changes it in place, and no reactive method runs. The outcomes are a tuple for this reason.
- By the documentation, a grid or a row narrower than 42rem stacks its views. So the form takes most
  of the width, and the results have their own tab.
- A line does not show a point between two gaps. A curve with one point done is drawn as a dot.
- The legend does not show that the curves past the eighth are dashed, so two curves look the same in
  it. The curves have colors of `ColorScale` instead.
- A value typed without Enter shows after 0.3 s. No setting for this delay was found.

**What does not meet the text.** A point done between two failed ones, in a curve with other points
done, does not show in the chart; the table has it. "First values" and "Second values" take 10,000 at most, also for the
fins, whose duplicates are dropped. The position of each row shows before its number: no option to
hide it was found.
