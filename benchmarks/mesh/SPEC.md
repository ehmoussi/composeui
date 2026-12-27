# Pipe in 3D: the app to write

Several developers write this same web app, each with a different framework. Each gets this text,
the module `part.py`, the script of the acceptance test, and the name and version of a framework.
The apps are then compared.

This text says what the user sees and does. How to build it is your choice.

## The app

An engineer looks at the stresses of a thick pipe that holds a pressure and bends. They choose how
fine the mesh is, the field to show, and the step of the loading. They turn the pipe, zoom, and
compare the steps.

The app has one page, titled "Pipe in 3D". You choose its layout and its look. Everything shows
together in a window of 1440 × 900 pixels, without tabs, and the 3D view is at least 800 × 600.

Write each label, text, and choice between quotation marks exactly as it is here. The acceptance
test finds them by their text or their accessible name:

- The accessible name of a field is its label. For a component of your framework that takes no such
  name, put the label's text just before it.
- A choice is a drop-down list: a native `<select>`, or a control that shows its choices, with their
  exact text, once clicked.
- The 3D view is one element, or a box around it, with the accessible name "Pipe".

## The data

`part.py` builds the pipe. Do not change it. The axis of the pipe is z, from 0 to 400 mm, and y goes
upward.

```python
part = build("Medium")
part.points                                # (n, 3): the nodes, in mm
part.cells                                 # (m, 8): the nodes of each hexahedron, in VTK's order
part.groups                                # (m,): 0 for the inner layer, 1 for the outer one
part.values("Von Mises stress (MPa)", 12)  # (n,): the value at each node, at the step 12
part.limits("Von Mises stress (MPa)")      # the lowest and the highest value over all the steps
part.displacements(12)                     # (n, 3): how far each node moves at the step 12, in mm
```

| Size | Hexahedra | Nodes | Quadrangles on the outside | Points and cells |
| --- | ---: | ---: | ---: | ---: |
| "Small" | 10,080 | 15,372 | 10,416 | 0.5 MB |
| "Medium" | 99,968 | 125,840 | 51,392 | 4.7 MB |
| "Large" | 1,000,160 | 1,104,312 | 207,552 | 45 MB |

| Field | Lowest | Highest |
| --- | ---: | ---: |
| "Von Mises stress (MPa)" | 0.0 | 211.7 |
| "Axial stress (MPa)" | -35.7 | 164.3 |
| "Displacement (mm)" | 0.00 | 0.54 |

There are 21 steps, from 0 to 20. At the step 0, each value is 0.

Take the values and the displacements from the `Part` that `build` gives, at its nodes: they stand
for the results of a solver, which has no formula. Do not make a `Part` with other points. Between
the nodes, on a cut, interpolate them.

The outside includes the wall of the bore. The sessions can share a `Part`. The server can build the
three sizes, and what it makes of them, before the first page opens, and keep them in memory: the
results give the time that it takes to start. `setup.sh` prepares none of it on the disk.

## What every app does

| Label | First value | Choices |
| --- | --- | --- |
| "Size" | Small | "Small", "Medium", "Large" |
| "Field" | Von Mises stress (MPa) | the three fields above |
| "Step" | 20 | an integer, 0 to 20: a field for a number, a slider, or both |

The page opens with the first values.

- **The pipe.** The view shows the outside of the mesh, whole and in its true proportions, on a
  plain background, seen from an angle that shows one end, the bore, and the length. The light and
  the shading, flat or smooth, are your choice.
- **The colors.** The color follows the values at the nodes and varies without steps inside a face.
  You choose a scale of at least three colors. It goes from the lowest to the highest value of the
  field over **all** the steps (`part.limits`), so that the same color means the same value at each
  step. At the step 0, the whole pipe therefore has one color, apart from the light.
- **The legend.** It shows the scale, the name of the field, and its two limits. It can be a part of
  the image.
- **The mouse.** A drag turns the pipe, and the wheel zooms.
- **The camera stays.** A change of the step or of the field changes the colors and the legend, not
  the view that the user chose. A change of the size can put the camera back at its start.
- **The state.** A text of the page says what the view shows, with the limits of the scale:
  "Shown: Medium, Axial stress (MPa), step 12, -35.7 to 164.3". Write the limits with one decimal
  or more, and "-" or "−". When the user narrows the scale, they are the narrowed limits.
- **A new size.** When it takes more than a second to show, the page says "Loading Medium" within
  this second, with the name of the size. A change of "Step" made meanwhile is not lost: the view
  ends on it.
- **Quick changes.** When the user moves "Step" fast, the view can leave out steps. It always ends
  on the last one that was asked.

When your framework cannot do one of these, leave it out and say so in your notes. The results give
it as failed. Do not work around it.

## What an app does if its framework can

These are what engineers ask of a viewer of results. No framework is expected to do all of them. Do
what yours offers, with its documented features. Do not write a renderer, a shader, or a geometric
algorithm to make up for it: leave the feature out, and say so in your notes. Each one is published
as present or absent.

| Label | What it does |
| --- | --- |
| "Edges" | a checkbox, off at first: the edges of the mesh show on the pipe |
| "Inner layer", "Outer layer" | two checkboxes, on at first: a group that is off no longer shows, and its removal shows what it hid |
| "Deformation" | a field for a number, 0 at first, up to 200: each node moves by its displacement at the step shown, times this number. The colors stay those of the field, and the camera stays |
| "Undeformed shape" | a checkbox, off at first: the outline or the edges of the pipe before it moves show with the deformed one |
| "Cut" | a checkbox, off at first: only the half of the pipe where x ≤ 0 shows, and the cut has the colors of the field. The plane passes through nodes at each size: to keep the hexahedra of this half does it |
| "Cut position (mm)" | a field for a number or a slider, -80 to 80, 0 at first: the cut moves to this x, and goes through the hexahedra |
| "Low", "High" | two fields for numbers, with the limits of the field: the user narrows the scale; the values outside have the color of the nearest limit |
| "Value" | a text: with the pointer over the pipe, or after a click on it, the value there: "Value: 163.2". It starts with "Value:" also when there is none |
| "Front view" | a button: the camera looks along the axis from the end z = 400, with y upward and x to the right |
| "Save image" | a button or a link: a PNG file of the view, with its legend |

At the end of your notes, list the other documented features of your 3D component that an engineer
would use, one line each. Do not add them to the app.

## The sessions

Two browsers never share a choice or a camera. Ten people can use the app at the same time.

What happens when the user reloads the page is not specified. Keep what your framework does, and
describe it in your notes.

## The rules

- **Versions:** Python 3.12, and the version of the framework that you are given. Record the exact
  version of every other package.
- **Packages for 3D:** take the first of these that does all of "What every app does" at the three
  sizes. When none does, take the one that does the most.
  1. a component of the framework, or of a library that comes with its name, also when it is a chart
     library's trace for meshes;
  2. the package that the official documentation of the framework gives for 3D meshes;
  3. a package that connects a 3D library to your framework, even from a third party, or the 3D
     library itself for a framework that you write the browser's code of: VTK, vtk.js, PyVista,
     three.js, or Babylon.js.

  Say in your notes which one, its last release, and what each one before it could not do. You can
  add `vtk`, `pyvista`, and `numpy` in each case.
- **Where the image is drawn** is your choice: in the browser, or on the server, which then sends
  images. Follow the documentation of your framework for a mesh of this size. The app can choose
  another way for each size. The results give it beside the times.
- **What is sent** is your choice too: the whole mesh or its outside only, all the steps at once or
  one at a time. Do not simplify the mesh: every quadrangle of the outside is drawn, also at a
  distance and while the pipe turns. Do not round the values, the displacements and the points either,
  even where the eye cannot see it: an engineer reads them. A page that draws gets the 32-bit floats of
  `part.py`. A compression that loses nothing is free, and so is its moment: at each request, or once,
  kept in memory and shared by the pages.
- **Processes:** the app runs on one machine, without Docker and without a service to install. The
  app can start other processes and use other ports of `localhost`.
- **The machine:** Linux, without a screen. Mesa's software EGL and OpenGL, and Xvfb, are installed;
  OSMesa is not. The server cannot count on a graphics card. `setup.sh` installs no system package.
- **Style:** write the app as an experienced user of the framework would for their team: clear,
  idiomatic, and with the performance advice of the official documentation applied. Do not add
  features that this text does not ask for.
- **Browser code:** write JavaScript or CSS of your own only where the framework needs it.
- **Network:** once started, the server and the page use only `localhost`. Turn off the usage
  statistics that the framework sends. The test blocks and reports every other request of the page.
- **The test:** do not detect it, and write no code for it alone.
- **Your own work:** write the app from this text. Do not look for an app that already does this.

## What is compared

For each size:

- **To the first image:** from the opening of the page, and from the choice of the size, to the pipe
  on the screen. The first time after the server starts, and the next times, are given apart.
- **From a step to another:** from the change of "Step" to the new colors on the screen, for
  jumps of 5 steps or more, up and down, without then with a "Deformation" of 100. The steps that
  the page has already shown, which the browser may have kept, are given apart.
- **A fast move:** how many of the 20 steps show while "Step" goes from 0 to 20 in two seconds.
- **To turn the pipe:** the images per second while the mouse drags it, and the time from a move of
  the mouse to the first image that follows. With a graphics card for the browser if the machine
  lets it, then without one.
- **The bytes exchanged:** to open the page, to show a size, for a step, and while the pipe turns.
- **The memory and the CPU time of the server,** for 1 session and for 10 that turn the pipe and
  change the step. The memory is the proportional set size (PSS) of all the processes that `run.sh`
  starts.
- **The memory of the page** in the browser.

And once:

- **The features** of the second table, present or absent.
- **The time that the server takes to start.**
- **The lines of code,** as in the benchmark of the study: without the blank lines and the comments,
  after a formatter (100 columns), with the files that a tool writes counted apart.

A size that an app cannot show is published as such, with what happens.

**How the times are read.** The script records the frames that the browser draws, with their times,
and looks at the 3D view alone. The text "Shown" plays no part. For each change, it gives two times:

- the first image that differs from the one before the change;
- the final image: the first one that no longer differs from the view one second after the last
  change. A server can send a rough image, then a fine one.

Two images are the same when their colors differ, on the pixels of the pipe, by less than 2 out of
255 on average, and by more than 16 on less than 1% of them: a compressed image is never twice the
same. For a new size, whose image hardly changes, the script looks for the small differences that
the facets make. The drag follows the same path for each app, with 60 moves per second for three
seconds. The results also give what
the script reads on a small page that only draws: no app can do better than this.

## What to deliver

One folder, with:

- the source of the app, and `part.py` unchanged;
- the pinned packages, in `requirements.txt`, and in a lock file for JavaScript;
- `setup.sh`, which installs and builds everything from an empty environment;
- `run.sh`, which starts everything that the app needs, for production as the documentation advises,
  and serves the page on the port of the `PORT` environment variable;
- `NOTES.md`, one page at most, and the list of the other features: the design, the 3D package,
  where the image is drawn, what is sent for a new step, each feature left out and why, the pages of
  the documentation that you followed, and what does not meet this text.

## The acceptance test

The same script runs for each app, in headless Chromium, on images of the 3D view. It compares the
hues, not the exact colors: the light changes along a curved surface. It checks:

1. **First image.** The pipe shows, whole, and takes a fair share of the view. It has several hues.
2. **Step.** At the step 0, the pipe has one hue. At the step 20, it has several again, and the same
   image as at first.
3. **Scale.** From the step 5 to the step 20, the hues of the first two fields change as a scale
   over all the steps makes them change. A scale that follows each step fails.
4. **Field.** Each field changes the hues, and not the outline of the pipe. "Shown" gives its name
   and its limits.
5. **Camera.** A diagonal drag changes the outline, and the wheel changes its size. A change of the
   step, and back, gives the same image as before.
6. **Sizes.** "Medium", then "Large", show within 60 seconds each. The page says "Loading", and a
   change of "Step" made meanwhile is the one that shows at the end.
7. **Quick changes.** Ten changes of "Step" in one second end on the image of the last one.
8. **Two sessions.** Two browsers show different steps and cameras at the same time.
9. **Features.** Each one that the page has does what the table says. One that is absent is no
   failure.
10. **Network.** The page asks for nothing outside of `localhost`.

A person then looks at the pipe, its colors, and its legend, and compares them with an image of
reference made by VTK.

The script, `acceptance.py` with its `page.py`, comes with this text, so you can run it yourself.
When the final test fails, you get its report and correct the app, 3 times at most. An app that
still fails is published with what does not work.
