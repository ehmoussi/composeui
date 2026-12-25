# Campaign explorer: the app to write

Several developers write this same web app, each with a different framework. Each gets this text,
the module `campaign.py`, the script of the acceptance test, and the name and version of a
framework. The apps are then compared.

This text says what the user sees and does. How to build it is your choice.

**This app is chosen to be hard for a framework that keeps its interface on the server.** Almost
every gesture changes several charts at once, over networks with a delay. An app whose code runs in
the browser is expected to do well. The comparison looks for where the others fall short, and
whether they stay comfortable to use. Write the best app that your framework allows, and do not
hide what it does badly.

## The app

A team has computed thousands of heat sinks. Together, they look for the few to build. An engineer
narrows the runs with sliders, points at one to see its warm-up, then goes through the best ones
with the keyboard and keeps or rejects each. A colleague does the same at the same time, from
another site.

The app has one page, titled "Campaign explorer". You choose its layout and its look. Everything
shows together in a window of 1440 × 900 pixels, without tabs. The table can scroll or have pages.

Write each label, text, and choice between quotation marks exactly as it is here. The acceptance
test finds them by their text or their accessible name:

- The accessible name of a field is its label. For a component of your framework that takes no such
  name, put the label's text just before it.
- The handles of a slider have the role `slider`, or are `<input type="range">`. Their accessible
  name holds the label, or the label's text is just before the slider.
- A choice is a drop-down list: a native `<select>`, or a control that shows its choices, with their
  exact text, once clicked.
- A chart is one element, or a box around it, with its title as its accessible name. Its title and
  the titles of its axes show.
- A text such as "Pointed: run 7" is in one element of its own.

## The data

`campaign.py` gives the runs. Do not change it.

```python
campaign = load("5,000 runs")
len(campaign)                                # 5000: the runs, numbered from 1
campaign.columns["Mass (g)"]                 # (5000,): the value of the run n is at n - 1
campaign.curve(7)                            # (200,): the temperature of the run 7 (°C)
TIMES                                        # (200,): the times of each curve, in seconds
```

- Each run has six inputs and four results, in `INPUTS` and `RESULTS`.
- A failed run has its inputs, and NaN for each result: 953 runs of the 5,000, and 9,459 of the
  50,000.
- The curves stand for a file per run. Read them with `campaign.curve`, and do not write its formula
  again. Send a curve to the page when its run becomes pointed or current, not before. The page can
  keep those that it has shown, and the server can keep them all.
- A curve can go over the final temperature on its way: the fan of some runs starts late.
- The numbers can be rounded where the eye cannot see it in a chart. The table shows the decimals
  that `INPUTS` and `RESULTS` give: "12" fins, and not "12.0".
- The server can load both sizes before the first page opens and share them between the sessions.
- The numbers are the same on each machine: the acceptance test checks those of the app against
  `campaign.py`.

"Campaign" is a choice between "5,000 runs", the first value, and "50,000 runs". A change of it puts
the filters back at their limits. It removes the selection, the current run, and the steps of
"Undo" and "Redo".

## What every app does

### The filters

Six sliders with two handles each, for the lowest and the highest value to show. Each handle takes
its values at the steps below, limits included, and the two values show beside the slider. A handle
takes the mouse and, once it has the focus, the arrow keys: one step for each press.

| Label | From | To | Step |
| --- | ---: | ---: | ---: |
| "Final temperature (°C)" | 25 | 180 | 1 |
| "Mass (g)" | 0 | 500 | 5 |
| "Pressure drop (Pa)" | 0 | 400 | 5 |
| "Cost (€)" | 0 | 20 | 0.5 |
| "Fins" | 4 | 30 | 1 |
| "Air speed (m/s)" | 0.5 | 8 | 0.1 |

- The **runs shown** are those inside every filter, bounds included, and inside the selections of
  the next section. Compare the values of `campaign.py` as they are: 60.04 °C is over 60. Round only
  the handle, to the decimals of its step: `0.5 + 7 * 0.1` is over 1.2 in floating point. A filter on
  a result leaves out the failed runs, except when its two handles are at their limits.
- The charts, the table, and the count follow **while the user drags a handle**, not only at the
  end. They can leave out values on the way. They always end on the last one. Do not animate the
  charts from a value to the next.
- A text counts them: "717 of 5000 runs", without a separator in the numbers.
- "Reset filters" is a button: it puts the six filters at their limits and removes the selections.

### The charts

| Title | Kind | x axis | y axis |
| --- | --- | --- | --- |
| "Mass and temperature" | points | "Mass (g)" | "Final temperature (°C)" |
| "Pressure and cost" | points | "Pressure drop (Pa)" | "Cost (€)" |
| "Fin heights" | histogram | "Fin height (mm)", 25 bars from 10 to 60 | "Runs" |
| "Powers" | histogram | "Power (W)", 20 bars from 20 to 120 | "Runs" |
| "Warm-up" | lines | "Time (s)" | "Temperature (°C)" |

- **The two charts of points** show a mark for each run that has results, at its exact place. The
  runs shown have a color, and the others are gray or fainter, or do not show. The axes go from the
  first to the last value of the slider of the same name, and stay there. Do not replace the points
  by a sample or by an image of their density, at the 50,000 runs too.
- **The two histograms** count the runs shown. A bar counts the values from its lower edge,
  included, to its upper edge, excluded. The last bar includes 60, or 120.
- **The decisions show** in the charts of points: a run that is kept and one that is rejected each
  have their color, with a legend.
- **What is on top.** The marks of the kept and rejected runs, then those of the current run and of
  the pointed run, are drawn over the others. The marks of the current and of the pointed run are
  at least 12 pixels wide, each in a color that nothing else in the chart has.
- **The selection.** A drag in either chart of points draws a rectangle, which stays drawn. It is a
  range of each of the two axes, like two filters more: when the button is released, only the runs
  inside are among the runs shown. A run that a filter hid, and that the filter gives back later,
  shows if it is inside. A failed run is inside none. Each chart has one rectangle at most, and a
  new one replaces it. With no run inside, the count is "0 of 5000 runs". A click in the chart,
  without a drag, removes its rectangle. A mode of the chart can choose what a drag does, as long as
  the page opens with the selection.

### The pointed run

When the pointer comes near the mark of a run shown, within 10 pixels, the nearest one is the
**pointed run**. A run that is not shown is never pointed. The test points at marks that have no
other near them, once the filters leave few runs. While it is pointed:

- its mark stands out in **both** charts of points;
- "Warm-up" shows its curve, beside that of the current run;
- a text says "Pointed: run 7". It is "Pointed: none" when the pointer leaves the marks.

### The table and the decisions

A table with the accessible name "Runs" has the runs shown, one row each. Its headers are "Run", the
names of the ten columns of `campaign.py` in their order, and "Decision", which is "Kept",
"Rejected", or empty. A failed run has empty results. The table opens in the order of the runs. A
click on a header sorts it upward, a second click downward. When a result sorts the table, the failed
runs are last both ways. The rows, the headers, and the cells have the roles of a table or of a grid.

- **The current run** is the row that the user clicked, or reached with the keyboard. It is marked
  in the table and in both charts of points, "Warm-up" shows its curve, and a text says "Current:
  run 12". Once it is no longer among the runs shown, there is no current run: "Current: none".
- **The keys** act while the table has the focus, which a click on a row gives it:

  | Key | What it does |
  | --- | --- |
  | ↓ and ↑ | the next and the previous row, which the table scrolls to, or turns its page to. Nothing at the ends |
  | K | keeps the current run: its decision becomes "Kept" |
  | R | rejects it: "Rejected" |
  | U | removes its decision |

- The same three actions have a button each: "Keep", "Reject", and "Clear".
- Each key counts. A user who presses ↓ K ↓ R in a fifth of a second decides on two different runs,
  whatever the delay of the network.
- A decision moves no row, also when the table is sorted by decision: the user sorts again for this.
- A text counts the decisions of the campaign: "Kept: 3, rejected: 5".
- **"Undo" and "Redo"**, two buttons, with Ctrl+Z and Ctrl+Shift+Z. A step is a decision of this
  page that changed a run: K on a run already kept is none. "Undo" gives the run the decision that
  it had before the last step, and "Redo" gives the step again, as many times as there are steps.
  Each press counts, as for the keys. A new step empties what "Redo" would give. When another page
  has changed the run since, "Undo" drops the step for good, changes nothing, and a text says "Undo:
  run 12 was changed by someone else".

### The team

- **The decisions are shared** by everyone who has the app open. A colleague's decision shows in the
  table, the charts, and the count within 5 seconds, without a gesture of the user.
- A colleague's decision changes neither the user's filters, selection, current run, nor the place
  where the table is scrolled.
- When two people decide on the same run, the last decision wins, and both see it.
- **The decisions last.** They are there after a restart of the server. Keep them in a file, such as
  a SQLite database, in the folder that the `DATA` environment variable names. Each size of campaign
  has its own.
- The filters, the selections, the pointed run, the current run, and the steps of "Undo" belong to a
  page: nobody else sees them.
- The page can show a decision before the server has it, when your framework documents it. The two
  must end the same: the test reads the decisions on a second page too.

### When the framework lacks something

Take the first of these that does it, and say in your notes which one:

1. what the framework gives, with the packages that its documentation builds it on;
2. a component of your own, written in the way that the framework documents for it. Its lines are
   counted apart, and the results say "not in the framework" beside its times;
3. nothing: leave it out. The results give it as failed.

Do not change the framework, use its private parts, or write a renderer of charts. A package that
your framework's documentation does not name, for a chart or a table, is of the second level: its
times are marked too. "Too slow" is a reason to go to the second level when you measured it: give the numbers.

## What an app does if its framework can

No framework is expected to do all of these. Do what yours offers, with its documented features.
Leave out the others, and say so in your notes. Each one is published as present or absent.

| Name | What it does |
| --- | --- |
| "Parallel axes" | a chart with a vertical axis per result, and a line per run shown. A drag on an axis narrows its filter |
| "Copy link" | a button or the address of the page: opened elsewhere, it shows the same filters |
| "Download CSV" | a button or a link: the runs shown, with the headers of the table, in its order |
| "Cut connection" | the network stops for 10 seconds. The page says it, and the decisions made meanwhile reach the server afterwards |

## The rules

- **Versions:** Python 3.12, and the version of the framework that you are given. Record the exact
  version of every other package.
- **Packages:** the framework, and those that its documentation uses for charts, tables, and shared
  data. When it names none, take a published one, in its documented use, and say why this one. Do
  not add a second UI framework: a library of components that comes with the name of your framework
  is a part of it.
- **Where the marks are drawn** is your choice: in the browser, or on the server, which then sends
  an exact image.
- **Where the work is done** is your choice: the filters and the counts can run on the server or in
  the browser, and the runs can be sent whole or in parts. Follow the documentation of your
  framework, and say in your notes what you chose. The app can choose another way for each size.
- **Browser code:** write JavaScript or CSS of your own only where the framework needs it. When its
  documentation advises browser code for a fast gesture, you can follow it: say for which gestures.
  The lines of each language are counted apart.
- **Processes:** the app runs on one machine, without Docker and without a service to install, such
  as Redis. Choose the number of processes as the documentation advises for a machine of 8 cores,
  and say it. They can use other ports of `localhost` between them, but the page reaches all of them
  through the port `PORT` alone.
- **Server:** you can set the documented options of the server, such as how long it keeps a connection
  open. List in your notes each one that is not at its default, and why.
- **Style:** write the app as an experienced user of the framework would for their team: clear,
  idiomatic, and with the performance advice of the official documentation applied. Do not add
  features that this text does not ask for.
- **Network:** once started, the server and the page use only `localhost`. Turn off the usage
  statistics that the framework sends. The test blocks and reports every other request of the page.
- **The test:** do not detect it, and write no code for it alone.
- **Your own work:** write the app from this text. Do not look for an app that already does this.

## What is compared

### The networks

The browser reaches the server through a relay that adds a delay and limits the rate, for every kind
of connection:

| Name | Round trip | Rate | Stands for |
| --- | ---: | ---: | --- |
| Local | 0 ms | no limit | the user's own computer |
| Site | 50 ms | 50 Mbit/s | another site of the company |
| Far | 150 ms | 10 Mbit/s | a VPN from home, or another continent |

To open a connection takes one more round trip, as TCP does. The rate is for all the connections of
a page together. Local goes through the relay too.

### The gestures

For each network and each size of campaign, from the gesture to the result **on the screen**:

| Gesture | What is timed | Comfortable | Usable |
| --- | --- | ---: | ---: |
| Point at a mark | to its mark in the other chart, and to its curve, apart | 100 ms | 300 ms |
| Drag a handle | the delay of the charts behind the hand | 100 ms | 300 ms |
| The same | the changes of the charts per second | 10 | 4 |
| Release a handle | to the final charts and table | 200 ms | 1 s |
| Release a selection | to both charts, the histograms, and the table | 200 ms | 1 s |
| Click a header | to the sorted rows | 200 ms | 1 s |
| Go to the middle of the table | to its rows | 200 ms | 1 s |
| Press ↓ | to the next row marked | 100 ms | 300 ms |
| Press K | to the decision in the table | 100 ms | 300 ms |
| ↓ K ten times in a second | to the last decision, and the decisions that are wrong | 200 ms, 0 wrong | 1 s, 0 wrong |
| Undo | to the former decision in the table | 100 ms | 300 ms |
| A colleague decides | to their decision on this page | 2 s | 5 s |
| Open the page | to the charts, the first time and the next ones | 2 s | 5 s |
| Change "Campaign" | to the charts of the new one | 2 s | 5 s |

These limits were fixed before any app was written, for what a person feels and not for what a
network allows. On Far, a result that comes from the server takes 150 ms at least: "Comfortable" is
then out of reach for the first gestures, and the comparison shows it. The curve of a new run comes
from the server for every app. A time over "Usable" is a failure of the gesture, not of the app. The
median and the slowest twentieth are both compared with the limits, once the time of the small page
described below is taken off.

**The drag** moves the highest handle of "Final temperature (°C)" from 180 to 40, at a constant
speed, in 3 seconds, with 60 moves per second, then stops. The script first moves the handle by
steps and keeps the picture of each value. The delay is the time from the hand at a value to the
first frame that shows this value, or a later one. A change is a frame that shows another value than
the one before.

### The load

For 1, 10, and 50 pages that drag, point, and decide at the same time, each for a minute:

- the times of the gestures of one more page, on the network Site. The others decide on runs that
  this page does not show;
- the CPU time and the memory of the server: the proportional set size (PSS) of all the processes
  that `run.sh` starts;
- the bytes exchanged by a page;
- the memory of the server one minute after the 50 pages close.

### The rest

- **The browser:** the memory of the page, and the same gestures with its processor slowed four
  times, as on a modest laptop. What the server does not do, the browser does. The times are read
  with a graphics card for the browser if the machine lets it, then without one.
- **A restart of the server** under an open page: what the page does without a reload. It works,
  says that the user must reload, or stays wrong. The results describe it, and say what the page
  lost.
- **The features** of "What an app does if its framework can", present or absent.
- **The lines of code** by language, without the blank lines and the comments, after a formatter
  (Ruff for Python, Prettier for the rest, 100 columns). The files that a tool writes and that you
  leave as they are are counted apart.

### How the times are read

The script records the frames that the browser draws, with their times, and looks at the pixels of
each chart and of the table, where the result must come. A text such as "Pointed" plays no part: an
app cannot show it early to gain time. A result is on the screen at the first frame that holds it
whole. The gestures follow the same path for each app. The results also give what the script reads
on a small page that only draws: no app can do better than this.

## What to deliver

One folder, with:

- the source of the app, and `campaign.py` unchanged;
- the pinned packages, in `requirements.txt`, and in a lock file for JavaScript;
- `setup.sh`, which installs and builds everything from an empty environment;
- `run.sh`, which starts everything that the app needs, for production as the documentation advises,
  serves the page on the port of the `PORT` environment variable, and keeps the decisions in the
  folder of `DATA`;
- `NOTES.md`, one page at most: the design, where the filters are computed, what is sent for each
  gesture, how a colleague's decision arrives, each feature left out and why, the pages of the
  documentation that you followed, what a reload of the page does, and what does not meet this text.

## The acceptance test

The same script runs for each app, in headless Chromium, on the network Local, then on Far for the
checks 2, 5, and 6. It checks:

1. **First page.** "5000 of 5000 runs", "Pointed: none", "Current: none", "Kept: 0, rejected: 0",
   and the five charts.
2. **Filters.** "Final temperature (°C)" up to 60 gives "1948 of 5000 runs". "Mass (g)" up to 150
   then gives 717, and "Pressure drop (Pa)" up to 50 gives 182. The charts and the table change
   before the handle is released. "Reset filters" gives 5000 again.
3. **Selection.** A rectangle in "Mass and temperature" keeps the runs that are inside it, and
   changes the other charts, the table, and the count. A click in the chart removes it.
4. **Pointed run.** The pointer on a mark of each chart of points gives the number of its run, and
   changes the other one and "Warm-up".
5. **Keyboard.** With the table sorted by number and a row clicked, ↓ K ↓ R in a fifth of a second,
   ten times, gives the right decision to each of the twenty runs, on a second page too.
6. **Undo.** Twenty "Undo" take back the twenty decisions, and "Redo" gives them again. A run that
   another page has changed since keeps its decision.
7. **Team.** A decision of a page shows on another within 5 seconds, on Local. The other page keeps
   its filters, its current run, and the place where its table is scrolled.
8. **Restart.** The server stops and starts again: the decisions are there.
9. **Large campaign.** With "50,000 runs", the first two filters of the check 2 give "19314 of 50000
   runs", then 7078.
10. **Features.** Each one that the page has does what the table says. One that is absent is no
    failure.
11. **Network.** The page asks for nothing outside of `localhost`.

A person then looks at the charts, drags the filters, and sorts the table.

The script, `acceptance.py`, comes with this text, so you can run it yourself. When the final test
fails, you get its report and correct the app, 3 times at most. An app that still fails is published
with what does not work.
