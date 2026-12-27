# Heat sink study: the app to write

Several developers write this same web app, each with a different framework. Each gets this text,
the model `thermal.py`, the script of the acceptance test, and the name and version of a framework.
The apps are then compared.

This text says what the user sees and does. How to build it is your choice.

## The app

An engineer looks for a heat sink that keeps a component at 90 °C or under. They describe the heat
sink in a form, choose one or two inputs to vary, and start a study. The study computes the highest
temperature of each combination. The engineer follows it, stops it, continues it, and reads the
results.

The app has one page, titled "Heat sink study". You choose its layout and its look. You can use
tabs, with titles among "Form", "Study", "Results", and "Points". "Run", "Stop", "Continue", the
status, and the count of points then show whatever the tab, and the drawing shows beside the form.
The page must be usable in a window of 1440 × 900 pixels.

Write each label, button, status, and message between quotation marks exactly as it is here. The
acceptance test finds them by their text or their accessible name:

- The accessible name of a field is its label. For a component of your framework that takes no such
  name, put the label's text just before it.
- A message can have a bullet or an icon around its text.
- A choice is a drop-down list: a native `<select>`, or a control that shows its choices, with their
  exact text, once clicked.
- No other button of the page has the name of a button of this text. The test leaves out those that
  the framework itself adds in the page's header.

## The form

| Label | Field of `HeatSink` | First value | Accepted |
| --- | --- | ---: | --- |
| "Material" | `conductivity` | Aluminium | the three choices below |
| "Base width (mm)" | `width` | 60 | over 0, up to 10,000 |
| "Base depth (mm)" | `depth` | 60 | over 0, up to 10,000 |
| "Base thickness (mm)" | `base_thickness` | 5 | over 0, up to 10,000 |
| "Fins" | `fin_count` | 12 | an integer, 1 to 200 |
| "Fin thickness (mm)" | `fin_thickness` | 1 | over 0, up to 10,000 |
| "Fin height (mm)" | `fin_height` | 30 | over 0, up to 10,000 |
| "Component width (mm)" | `source_width` | 30 | over 0, up to 10,000 |
| "Power (W)" | `power` | 60 | over 0, up to 10,000 |
| "Air speed (m/s)" | `air_speed` | 2 | over 0, up to 10,000 |
| "Air temperature (°C)" | `air_temperature` | 25 | over -273.15, up to 10,000 |

The materials are "Aluminium" (200 W/m/K), "Copper" (390), and "Steel" (50).

A value counts once the user leaves the field or presses Enter. The app can also take it sooner.
The test replaces the whole text of a field in one step, then presses Enter at once.

Two checks concern several fields. Their message shows near the form as soon as the values are
wrong, and goes away once they are right:

- **The fins fit on the base:** `fin_count * fin_thickness < width`. Otherwise: "60 fins take 60 mm
  of the 60 mm base", with the user's numbers, written as Python's `:g` format does.
- **The component fits under the base:** `source_width <= width`. Otherwise: "The component is wider
  than the base".

For a value out of its range, the app shows a message that you write, or keeps the user from
entering it.

## The drawing

A drawing shows the section of the heat sink, to scale: the base, each fin, and the component under
the base. The fins are at equal distances, with half a gap at each end.

Its caption gives the number of fins, the gap, and the height: "12 fins, gap 4 mm, height 30 mm".
The gap is `width / fin_count - fin_thickness`. Write the numbers as Python's `:g` format does.

The drawing is one element, or a box around it, with the accessible name "Heat sink section". Make
it as you like: a component of the framework, a chart or drawing package, or SVG that your code
writes.

The drawing and its caption change together, each time that a value of the form changes, also
while a study runs. While the form is wrong, they can stay as they were.

## The study

The user chooses what varies:

| Label | First value |
| --- | ---: |
| "First input" | Fins |
| "First from" | 4 |
| "First to" | 40 |
| "First values" | 19 |
| "Second input" | Fin thickness (mm) |
| "Second from" | 0.5 |
| "Second to" | 2 |
| "Second values" | 16 |

- Each input is one of these: "Fins", "Fin thickness (mm)", "Fin height (mm)", "Air speed (m/s)",
  "Air temperature (°C)", "Power (W)". The second can also be "None".
- The values are `numpy.linspace(from, to, values)`. For the fins, round them with
  `numpy.round` and drop the duplicates.
- The points are every combination, in the order of `itertools.product(first, second)`. The other
  inputs have the form's values.

"Run" starts the study with the values that the page shows at that time. A later change of the form
does not change the study that runs. A click on "Run" starts nothing, shows why, and keeps the
results shown in the cases below. "Run" stays enabled in these cases, so that the user can read why:

- the form is wrong;
- the two inputs are the same;
- a "from" is not under its "to", or either is out of the field's range, unless the app keeps the
  user from entering such a value;
- there are fewer than 2 values for an input, once the duplicates are dropped, or more than 2,000
  points in all.

You write these messages. They go away at the next change of the form or of the study's fields.

### The computation

Compute a point with:

```python
thermal.solve(sink, refinement=2).highest
```

- Do not change `thermal.py`, and do not write the model again in another language.
- Compute the points of a study one after another, in their order. Do not share a computation
  between two studies, and do not cache its results.
- Where the computation runs (a thread, another process, a task queue) is your choice. Follow the
  documentation of your framework. Say in your notes what you chose. The results give it beside the
  times.
- Ten studies can run at the same time, and the choice matters then. This is what a study of 18
  points takes on the test machine, with Python 3.12, when several run at once:

  | Studies at once | In threads of one process | In a process each |
  | ---: | ---: | ---: |
  | 1 | 0.9 s | 0.9 s |
  | 2 | 7 s | 1 s |
  | 4 | 33 s | 1 to 1.6 s |

- `solve` raises a `ValueError` for a heat sink that is not possible. The point is then failed, with
  the text of the error, and the study goes on.

### The buttons and the status

The page shows the status as "Status: Running", with one of these words:

| Status | "Run" | "Stop" | "Continue" |
| --- | --- | --- | --- |
| "Ready": no study yet | enabled | disabled | disabled |
| "Running" | disabled | enabled | disabled |
| "Stopped" | enabled | disabled | enabled |
| "Finished" | enabled | disabled | disabled |

- "Stop" can let the current point end. It keeps every point that the page showed as computed. The
  status becomes "Stopped" only once nothing of the study is computed any more: the count of points
  does not change afterwards. If no point is left, the status is "Finished".
- "Continue" computes only the points that are left, with the inputs of the study, not those of the
  form.
- "Run" replaces the study shown with a new one.

A progress bar shows how much of the study is over. Beside it, a text counts the points over,
failed ones included: "120 / 304 points".

## The results

The results show the points computed so far. While a study runs, the progress and the results
change once a second. The test accepts 0.7 to 1.6 seconds in the median, and 3 seconds at most. The
end of the study can show at once.

- **A summary** of three texts, once a point is done:
  - "Coolest: 51.5 °C", with one decimal, then the inputs of that point as you like;
  - "At 90 °C or under: 204";
  - "Failed: 21".
- **A chart** of the highest temperature. The first input is on the x axis, and each value of the
  second has its own curve, named in a legend. A line shows the limit of 90 °C. The axes have a
  title. A failed point leaves a gap or no mark, never a false value. The pointer over a point shows
  its values.
- **A table** of every point: its number from 1, the inputs that vary, the highest temperature, the
  state ("Waiting", "Done", or "Failed"), and the error. The user can sort it by a column. It can
  scroll or have pages.
- **A button or a link, "Download CSV"**, for the rows of the table, in the order of their numbers.
  The header is `point`, the `HeatSink` fields that vary, `highest`, `state`, `error`, such as
  `point,fin_count,fin_thickness,highest,state,error`. Write the temperatures with 3 decimals or
  more. A point that is waiting or failed has an empty `highest`. `state` has the words of the
  table. The test reads the numbers as numbers: `4` and `4.0` are the same.

## The sessions

Two browsers never share a form or a study. Ten people can use the app at the same time, each with a
study that runs. Two tabs of one browser do what your framework does.

What happens to a study when the user reloads or closes the page is not specified. Keep what your
framework does, without code for it, and describe it in your notes. If your framework has no
sessions, write the smallest one: an identifier made when the page loads.

## The rules

- **Versions:** Python 3.12, and the version of the framework that you are given. Record the exact
  version of every other package.
- **Packages:** the framework, and those that its documentation uses for charts, drawings, tables,
  and background work. Do not add a second UI framework: a library of
  components that comes with the name of your framework is a part of it.
- **Processes:** the app runs on one machine, without Docker and without a service to install, such
  as Redis. When the documentation advises one for production, use what it gives without it, and say
  so in your notes. One server process answers the page, unless the framework needs one per
  session. The app can start other processes and use other ports of `localhost`.
- **Style:** write the app as an experienced user of the framework would for their team: clear,
  idiomatic, and with the performance advice of the official documentation applied. Do not add
  features that this text does not ask for.
- **Browser code:** write JavaScript or CSS of your own only where the framework needs it.
- **Network:** once started, the server and the page use only `localhost`. Turn off the usage
  statistics that the framework sends. The test blocks and reports every other request of the page.
- **The test:** do not detect it, and write no code for it alone.
- **Your own work:** write the app from this text. Do not look for an app that already does this
  study, in the examples of the framework or elsewhere, and do not open one that you come across.

## What is compared

- **From an input to the drawing:** from the change of the field's text to the new caption, with and
  without a study that runs.
- **To start:** from the click on "Run" to "Status: Running".
- **To stop:** from the click on "Stop", at a fixed number of points, to "Status: Stopped".
- **The length of a study,** alone, and with ten sessions that each run one.
- **The memory, the CPU time, and the bytes exchanged,** for 1 and 10 sessions. The memory is the
  proportional set size (PSS) of all the processes that `run.sh` starts.
- **The memory left** one minute after the 10 sessions close their pages, with the settings that the
  framework has by default.
- **The lines of code,** without the blank lines and the comments, after a formatter (Ruff for
  Python, Prettier for the rest, 100 columns). Configuration files, and the files that a
  tool of the framework writes and that you leave as they are, are counted apart. A dense style
  gains nothing.

What a reload keeps, how the table sends its rows, and where the computation runs are described, not
ranked.

## What to deliver

One folder, with:

- the source of the app, and `thermal.py` unchanged;
- the pinned packages, in `requirements.txt`, and in a lock file for JavaScript;
- `setup.sh`, which installs and builds everything from an empty environment;
- `run.sh`, which starts everything that the app needs, for production as the documentation advises,
  and serves the page on the port of the `PORT` environment variable;
- `NOTES.md`, one page at most: the design, the files that a tool wrote, where the computation runs,
  how the table sends its rows, the pages of the documentation that you followed, what a reload
  does, and what does not meet this text.

## The acceptance test

The same script runs for each app, in headless Chromium. It checks:

1. **Drawing.** The caption is "12 fins, gap 4 mm, height 30 mm". With 20 fins, it becomes "20 fins,
   gap 2 mm, height 30 mm", and the drawing changes.
2. **Form.** With 60 fins, "60 fins take 60 mm of the 60 mm base" shows, and "Run" starts nothing.
   With 12 fins, the message goes away. The same goes for a component of 70 mm. A base depth of -5
   starts nothing either.
3. **Whole study.** "Run" with the first values of the page ends at "304 / 304 points" and
   "Finished", with "Coolest: 51.5 °C" (34 fins of 0.5 mm), "At 90 °C or under: 204", and "Failed:
   21". The CSV file has the temperatures of `thermal.solve`, within 0.001 °C. The count changes
   about once a second.
4. **Page alive.** While this study runs, a change of "Fin height (mm)" changes the drawing, and not
   the study. The summary changes before the end of the study.
5. **Refused studies.** After this study, "Run" starts nothing for each case of "The study", and the
   results stay.
6. **Stop and Continue.** Stopped before its end, a study of 147 points keeps the points computed,
   and their count no longer changes. A change of "Power (W)" and then "Continue" give the
   temperatures that the study had without a stop.
7. **Two sessions.** Two browsers run different studies at the same time, and each sees only its
   own. The first one is for another heat sink, in copper, with a power of 80 W. The second study
   has "None" as its second input: it has 19 points, and "Coolest: 55.9 °C".
8. **Network.** The page asks for nothing outside of `localhost`.

The enabled buttons are checked in each status. A person then looks at the drawing and the chart,
and sorts the table.

The script, `acceptance.py`, comes with this text, so you can run it yourself. Its first lines say
how. When the final test fails, you get its report and correct the app, 3 times at most. An app that
still fails is published with what does not work.