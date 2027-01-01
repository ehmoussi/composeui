# Showing results

These views show what the app computed: a number, a message, a formatted text, an image, or a
drawing. For a table, a curve, a map or a 3D mesh, see [Tables](tables.md), [Charts](charts.md),
[Maps](maps.md), and [Meshes](meshes.md).

## Metric

A `MetricView` shows a figure to read at a glance, for example the number of jobs running.
It shows its `label` and its `value` in large type. A badge shows the change since some
point: `delta` is the change, and `delta_text` says the point, for example "since
yesterday". A rise shows green and a fall red, by default. To show a row of metrics, put
them in a `HorizontalView`.

| Web | Qt | Textual |
| --- | --- | --- |
| ![Completed tasks shows 42 with a change since yesterday](../images/guide/metric-web.png) | ![Completed tasks shows 42 with a change since yesterday, on Qt](../images/guide/metric-qt.png) | ![Completed tasks shows 42 with a change since yesterday, in a terminal](../images/guide/metric-textual.png) |

Set `delta_format` to a Python number format, such as `".1f"` for one decimal place:

```python
import composeui as cui

metric = cui.MetricView(
    label="Completed tasks",
    value="42",
    delta=1 / 3,
    delta_text="since yesterday",
    delta_format=".1f",
)
```

The badge shows `↑ 0.3 since yesterday`. Use `",.2f"` for thousands separators and two
decimal places, or `".1%"` to show `0.125` as `12.5%`. The default, `".15g"`, keeps up to
15 significant digits. The format applies to the change's magnitude; its original sign
still sets the arrow, and the color with `better`, even if rounding shows zero. The app
supplies `value` and `delta`; the view does not calculate the change. Set `delta=None` to
hide the badge. An invalid format raises `ValueError` when the view is created or the
format is assigned. The format can have at most 64 characters, with width and precision at
most 1,000. These limits prevent excessive memory use when the view formats the change.

Set `better` to say which way the figure is better. The default, `Better.HIGHER`, means
that a higher figure is better: a rise is green and a fall is red. Set `better=Better.LOWER`
for a figure that is better when lower, such as the number of failed tasks:

```python
import composeui as cui

failed = cui.MetricView(label="Failed tasks", value="3", delta=2, better=cui.Better.LOWER)
```

The badge shows `↑ 2` in red. `Better.NEITHER` keeps the badge gray, for a figure such as a
temperature. [`src/examples/velib.py`](../../src/examples/velib.py) shows its empty and full
stations this way.

A study saves `value` and `delta`. It does not save `delta_format`, the texts or `better`: they
are part of the app's code, not of the user's data.

Qt and Textual show the value in bold, and the web as a daisyUI stat.

## Log message

A `LogView` shows a message to the user in the page, for example the error of an import.
Set its `log_message`, and its `log_type` (`LogType`: `ERROR`, the default, `WARNING`, or
`INFO`). Here, `import_log` is a `LogView` of the main view:

```python
import composeui as cui

main_view.import_log.log_message = "The file has no column named radius."
main_view.import_log.log_type = cui.LogType.WARNING
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The warning says the file has no column named radius](../images/guide/log-message-web.png) | ![The warning says the file has no column named radius, on Qt](../images/guide/log-message-qt.png) | ![The warning says the file has no column named radius, in a terminal](../images/guide/log-message-textual.png) |

The view hides while `log_message` is empty. An error shows in red and a warning in orange. A
[check of a row](../user-guide/forms.md#check-a-form) writes the same two fields of the row, and the
row shows its message under its field.

The message is study data: a study saves and opens it, and New resets it. This fits a message
about the study, such as the error of an import or of a check. For a message of the app, such
as the status of a run, tag the two fields `UI_TEXT` in a subclass. A study then never saves
or opens them. New still sets them back to their first value, as it does with each text of the
views:

```python
import attrs

import composeui as cui


@cui.define_view
class StatusView(cui.LogView):
    log_message: str = attrs.field(default="", metadata={cui.UI_TEXT: True})
    log_type: cui.LogType = attrs.field(default=cui.LogType.INFO, metadata={cui.UI_TEXT: True})
```

Qt shows a `QLabel`, Textual a `Label`, and the web a paragraph that screen readers read
when it changes (`aria-live="polite"`).

A new message replaces the last one. To show a stream of output, such as the output of a
process, use a [console](text-editor-and-console.md#console).

## Markdown

A `MarkdownView` shows read-only Markdown `text`, for example a help page or the summary of
a report. Its links open in the browser. The view never reads raw HTML in the text as
markup: it shows it as text.

| Web | Qt | Textual |
| --- | --- | --- |
| ![A Markdown heading and two list items render as formatted text](../images/widgets/MarkdownView-web.png) | ![A Markdown heading and two list items render as formatted text, on Qt](../images/widgets/MarkdownView-qt.png) | ![A Markdown heading and two list items render as formatted text, in a terminal](../images/widgets/MarkdownView-textual.png) |

By default, the web and Textual show the whole text, and Qt gives the view the spare height of
its column. Set `max_height`, in pixels, to keep a long text short, for example
`max_height=300`. The view then scrolls the rest of its text, with the mouse, or with the keys
once it has the focus. A new `text` shows from its top. On Textual, a line is about 16 pixels.
A study does not save `max_height`.

[`src/examples/earthquakes/analysis_app.py`](../../src/examples/earthquakes/analysis_app.py) and
[`src/examples/heatsink/study.py`](../../src/examples/heatsink/study.py) show a report in Markdown.

## Image

An `ImageView` shows an image, for example a logo or a figure that an analysis made. Its `image`
is a file's `Path` or a file's content as `bytes`. `show_figure` shows a Matplotlib figure, as a
PNG image at the figure's own size. It needs Matplotlib, which the `report` extra installs:

```python
from pathlib import Path

from matplotlib.figure import Figure

import composeui as cui


@cui.define_view
class ReportMainView(cui.MainView):
    logo: cui.ImageView = cui.child(
        cui.ImageView, image=Path("logo.png"), description="The lab's logo"
    )
    curve: cui.ImageView = cui.child(cui.ImageView, description="Pressure over time")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        figure = Figure(figsize=(6, 3))
        figure.add_subplot().plot([0, 1, 2], [3, 1, 2])
        self.curve.show_figure(figure)
```

| Web | Qt | Textual without pixel graphics |
| --- | --- | --- |
| ![The browser shows a Matplotlib curve of the pressure over time](../images/guide/image-web.png) | ![Qt shows the same curve](../images/guide/image-qt.png) | ![The terminal shows the description Pressure over time](../images/guide/image-textual.png) |

Set `image` again to show another image. `show_figure` draws the figure once: call it again after
the figure changes. A file is read each time the image shows, so set `image` again after the file
changes.

- **Size.** An image shows at its own size, and shrinks to the width that it has. It keeps its
  proportions. `height` sets its height in pixels, and can make it grow.
- **Description.** `description` says what the image shows, for a screen reader. Without an image,
  or with one that the backend cannot draw, the view shows this text.
- **Saved state.** A study saves none of `image`, `height`, and `description`. A study can come
  from a user, so it must not name a file for the app to show. To show an image again after a
  study opens, set it in `MainView.loaded`.

Qt shows the image in a `QLabel`, and reads the types that its plugins have, such as PNG, JPEG, and
SVG. The web shows an `<img>` of PNG, JPEG, GIF, WebP, BMP, ICO, or SVG, and only the session that
shows the image can get it. It does not serve any other type of file, whatever its name.

Textual shows the `description`, unless all of these are true. Then it draws the image in pixels:

- The app has the `terminal-images` extra, which installs
  [`textual-image`](https://github.com/lnqs/textual-image).
- Python is 3.12 or later.
- The terminal supports Sixel or Kitty graphics. `textual-image` asks the terminal when the app
  starts.
- Pillow can read the image: an SVG shows its `description`.

The other terminals show the `description`. They show no image in characters, because a figure
is hard to read that way. For a chart in any terminal, use a [`ChartView`](charts.md).

[`src/examples/gallery.py`](../../src/examples/gallery.py) shows a logo from a file.
[`src/examples/earthquakes/analysis_app.py`](../../src/examples/earthquakes/analysis_app.py) shows
a Matplotlib figure that a [task](../user-guide/tasks.md) of the app draws again as PNG bytes when a
slider moves.

## Drawing

A `DrawingView` shows a diagram made of lines, shapes, and text. To update the diagram, set a
new `shapes` list. Each backend draws the shapes itself, without an image.

| Web | Qt | Textual |
| --- | --- | --- |
| ![A beam has a point load labeled F = 25 kN, in the browser](../images/guide/drawing-web.png) | ![The same beam and load on Qt](../images/guide/drawing-qt.png) | ![Terminal characters draw the beam and its load](../images/guide/drawing-textual.png) |

```python
import composeui as cui


@cui.define_view
class BeamMainView(cui.MainView):
    app_title = "Beam"
    extension = ".beam"

    beam: cui.DrawingView = cui.child(
        cui.DrawingView,
        bounds=(-1, -1, 11, 3),
        description="A beam with a point load",
        shapes=[
            cui.LineShape((0, 0), (10, 0)),
            cui.PolygonShape([(0, 0), (-0.3, -0.5), (0.3, -0.5)], fill=True),
            cui.ArrowShape((4, 2), (4, 0), color="#dc2626"),
            cui.TextShape((4, 2.4), "F = 25 kN", anchor=cui.TextAnchor.MIDDLE),
        ],
    )
```

The shapes are drawn in order, the later ones on top. A point is an `(x, y)` pair:

| Shape | What it draws | Required | Optional |
| --- | --- | --- | --- |
| `LineShape` | A straight line | `start`, `end` | `color`, `style`, `weight` |
| `PolylineShape` | Connected lines that stay open | `points`, at least 2 | `color`, `style`, `weight` |
| `PolygonShape` | A closed shape through its points | `points`, at least 3 | `color`, `style`, `fill`, `fill_color`, `fill_pattern`, `weight` |
| `CircleShape` | A circle, with a radius in the coordinates of the drawing | `center`, `radius`, above 0 | `color`, `style`, `fill`, `fill_color`, `fill_pattern`, `weight` |
| `ArrowShape` | A straight line with a head at its end | `start`, `end`, which has the head | `color`, `style`, `weight` |
| `TextShape` | A text at a position | `position`, `text` | `color`, `anchor`, `role` |
| `DimensionShape` | A measurement: a line with a tick at each end and a label | `start`, `end`, `text` | `color`, `style`, `weight`, `role` |

- **`color`** is `#rrggbb`. Without a color, the shape has the theme's text color. A shape's
  `color` overrides the color of its role.
- **`fill`** gives the inside of a shape the shape's `color`, or its `fill_color` if you set one,
  such as a pale area in a dark outline.
- **`fill_pattern`** is a `FillPattern`: `SOLID` (the default), `HATCHED` (lines that rise to
  the right), `BACK_HATCHED` (lines that fall to the right), or `CROSS_HATCHED` (both). It applies
  only with `fill`. The lines of a hatch have the `fill_color`, or else the `color`. The shapes
  under a hatch show between its lines. To hatch a pale area, put a solid shape under a hatched
  one.
- **Shapes that share an edge,** such as the layers of a section, need one `color` for their
  lines. Give each shape its own `fill_color`. A line is centered on its shape's edge, so on a
  shared edge, the later shape's line covers the earlier shape's line. In two colors, one shape
  seems to step over the other. In one color, the shared edge is one line.
- **`style`** is a [`LineStyle`](chart-axes.md#reference-lines).
- **`anchor`** is a `TextAnchor` (`START`, `MIDDLE`, or `END`). It says which part of the text
  stands at its position.
- **`weight`** is a `LineWeight` (`LIGHT`, `NORMAL`, or `HEAVY`). It says how heavy a line is.
- **`role`** is a [`TextRole`](basic-widgets.md#label), as on a label.
- **A `DimensionShape`** has a `LineWeight.LIGHT` line by default. Its label stands on the right
  of the line that goes from `start` to `end`, so it is below the line when `start` is on the
  left. On a sloped or vertical line, the text starts at the label's position and runs away from
  the line.
- **Invalid values.** A value that is not finite, a radius of 0 or less, a bad color, or too few
  points raise a `ValueError` when the app makes the shape.

The view has these fields:

- **`bounds`** is the area shown: `(x_min, y_min, x_max, y_max)`. Without it, the view fits the
  shapes. Set it when a shape moves, so that the scale stays the same. Each minimum must be
  below its maximum. The view shows only this area. A text that starts inside it can run past
  its edge.
- **`description`** says what the drawing shows, for a screen reader and for Textual. Without
  it, the text of the shapes is used.
- **`height`** is the height on screen, in pixels (a terminal row is about 16 pixels). Without
  it, Qt fills the room that the layout gives, Textual takes 16 rows, and the web is at most 288
  pixels high. On a narrow page, the web makes the drawing smaller than its height.

The y axis goes up, and both axes have one scale, so a circle stays round. When the view changes
size, these things keep their size on screen: a text, the width of the lines, the head of an
arrow, the ticks of a dimension, with the distance of its label from its line, and the lines of a
hatch, with the distance between them. A study saves the shapes and the bounds, but not the
`height`. A shape's text is the app's data: translate it before making the shape.

Qt paints the shapes on a `QWidget`, and the web shows them as SVG. Textual draws them with colored
braille characters. It writes the text over them, and the description on the last row. Textual
differs in five ways:

- **Each line is solid.** Textual ignores `style`.
- **A line's weight is its width or its look.** `HEAVY` is two dots wide. `LIGHT` is dimmed, as
  a terminal has nothing thinner than a dot.
- **A character has one color.** Where lines of two colors cross, the last shape's color shows.
  The dots of a hatch next to a line take the line's color: a thin hatched shape can show only
  its line's color.
- **A text does not cover another text.** Textual moves it to the nearest free row.
- **A hatch covers what is under it.** As a character has one color, Textual clears the dots
  between the lines of a hatch. A solid shape under a hatched one does not show.
