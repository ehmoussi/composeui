# Choices

These fields choose among values: an option on or off, one choice of a long list, or several. For a
short list, see the drop-down list and the radio buttons of
[Forms](../user-guide/forms.md#forms-and-their-fields).

## Switch

A `SwitchView` is a check box drawn as a switch: a track with a knob. Use it for a setting
that applies as soon as the user turns it on or off, such as live updates. Use a check box
for an option that the app reads later, for example when the user submits a form.

| View | Web | Qt | Textual |
| --- | --- | --- | --- |
| Check box | ![A checked box labeled Live updates](../images/guide/checkbox-web.png) | ![A checked box labeled Live updates, on Qt](../images/guide/checkbox-qt.png) | ![A checked box labeled Live updates, in a terminal](../images/guide/checkbox-textual.png) |
| Switch | ![The Live updates switch is on](../images/guide/switch-web.png) | ![The Live updates switch is on, in a Qt window](../images/guide/switch-qt.png) | ![The Live updates switch is on, in a terminal](../images/guide/switch-textual.png) |

```python
import composeui as cui


@cui.define_view
class MonitorView(cui.MainView):
    live: cui.SwitchView = cui.child(cui.SwitchView, text="Live updates")
    status: cui.LabelView = cui.field(cui.LabelView, omit=True)

    @cui.reactive
    def show_status(self) -> None:
        self.status.text = "Live" if self.live.is_checked else "Paused"


app = cui.Application(build_main_view=MonitorView)
main_view = app.main_view
assert main_view.status.text == "Paused"
main_view.live.is_checked = True
assert main_view.status.text == "Live"
```

A switch has the fields and the signal of a `CheckBoxView`: `text` beside it, `is_checked`,
and `toggled` when the user turns it on or off. The state saves `is_checked`. A switch has no
form row of its own.

Qt shows a `QCheckBox` that it paints as a switch, in the palette's colors. Textual shows a
`Checkbox` whose button is a switch, and the web daisyUI's toggle, which a screen reader reads
out as a switch.

## Drop-down list with a search

With `has_search`, a `ComboBoxView` opens its list with a search field, for a long list of
`values`, such as the groups of a mesh. The list shows only the choices whose label holds the
text of the search, in any case.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Mesh group search for 0012 shows matching group names](../images/guide/searchable-choice-web.png) | ![The Mesh group search for 0012 shows matching group names, on Qt](../images/guide/searchable-choice-qt.png) | ![The Mesh group search for 0012 shows matching group names, in a terminal](../images/guide/searchable-choice-textual.png) |

```python
import composeui as cui


@cui.define_view
class GroupForm(cui.FormView):
    group: cui.FormComboBoxView[str] = cui.child(
        cui.FormComboBoxView,
        label="Mesh group",
        values={f"GROUP_{index:05}": f"GROUP_{index:05}" for index in range(5000)},
        has_search=True,
    )


form = GroupForm()
assert len(form.group.shown.options) == 100  # the first 100 choices
assert form.group.shown.more == "4900 more: refine the search"
form.group.search = "0012"
assert form.group.shown.options[0] == ("GROUP_00012", "GROUP_00012")
```

- **The choices shown.** The list shows at most `max_shown` choices (100), in the order of
  `values`. A line under them says how many more the search finds: `more_text`
  ("{count} more: refine the search"). `shown` gives the choices that the open list shows and
  that line, `""` for none.
- **The choice.** `value` and `value_changed` work as for a list without a search (see
  [Forms and their fields](../user-guide/forms.md#forms-and-their-fields)). A click on a choice, or
  Enter, picks it and closes the list. Before an arrow key, Enter picks the current choice if the
  list shows it, else the first one. Enter counts all the text typed, also on the web, where the
  list can still show the choices of an older text. The line of how many more is not a choice.
- **The search.** `search` holds the text of the search field. Code can set it too. A study does not
  save it, but a session keeps it (see
  [What a session keeps](../user-guide/saving-and-loading-state.md#what-a-session-keeps)).
  `search_text` is the field's placeholder ("Search").
- **The opening.** `opened` reports each time the user opens the list. Use it for an app that
  checks its choices only then, such as whether each machine answers. The callback can change
  `values` while the list is open: the list shows the new ones. Only a list with a search
  reports its opening: the web can't tell when a `<select>` opens.

What each backend shows, with `has_search`:

- **Qt** shows a `QComboBox` whose list is a pop-up of its own: a search field above a
  `QListWidget`. The arrow keys in the search field move in the list, and Escape closes it.
- **Textual** shows a `Select`. While its list is open, the keys typed edit the search, and
  Backspace erases its last character. The line of the `Select` then shows the search in place
  of the choice. The arrow keys and Enter work the list as usual. A `Select` narrower than its
  choice cuts it with "…", and its open list shows it whole.
- **The web** shows a daisyUI dropdown with a search field above a list of buttons, in place of a
  `<select>`. It is open while the focus is in it. The arrow keys move from the search field
  through the choices, Tab leaves the list, and Escape closes it.

## Choices of several values

A `CheckListView` and a `MultiComboBoxView` pick several of their `values`, for example the bases
that a dashboard shows. A check list shows a check box per choice. A multi-combobox shows the
same list in a drop-down list, for a long list or a narrow sidebar.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Bases field shows Unter above the selected Morning, Noon, and Evening choices](../images/guide/multiple-choices-web.png) | ![The Bases field shows Unter above the selected Morning, Noon, and Evening choices, on Qt](../images/guide/multiple-choices-qt.png) | ![The Bases field shows Unter above the selected Morning, Noon, and Evening choices, in a terminal](../images/guide/multiple-choices-textual.png) |

```python
import composeui as cui


@cui.define_view
class Filters(cui.FormView):
    bases: cui.FormMultiComboBoxView[str] = cui.child(
        cui.FormMultiComboBoxView,
        label="Bases",
        values={"Unter": "B02512", "Hinter": "B02598", "Weiter": "B02617"},
        selected=["B02512"],
    )
    hours: cui.CheckListView[int] = cui.child(
        cui.CheckListView, values={"Morning": 9, "Noon": 12, "Evening": 19}, has_search=True
    )


filters = Filters()
assert filters.bases.summary == "Unter"
filters.hours.search = "n"  # "Morning", "Noon" and "Evening" hold it
assert filters.hours.check_all(is_checked=True)
assert filters.hours.selected == [9, 12, 19]
```

- **The choice.** `values` maps each label to its value, as for a
  [choice of one](../user-guide/forms.md#forms-and-their-fields). `selected` holds the values
  chosen, in the order of `values`, each once. A value that is not one of `values` raises
  `ValueError`. New `values` drop the selected values that they no longer hold. `selected_changed`
  reports the user's changes.
- **The check-all box.** It checks or unchecks all the choices shown. It shows partly checked
  while only some of them are checked, and a click then checks them all. Set `has_check_all` to
  `False` to hide it. `check_all(is_checked=...)` does the same from code.
- **The search.** With `has_search`, a search field shows only the choices whose label holds its
  text, in any case. The check-all box then acts on the choices shown only. A study doesn't
  save the search, but a session keeps it (see
  [What a session keeps](../user-guide/saving-and-loading-state.md#what-a-session-keeps)).
- **What the closed list shows.** A multi-combobox shows its `summary`: the label of the choice,
  `check_all_text` ("All") while all are chosen, `count_text` ("{count} selected") for several,
  and `empty_text` ("None") for none.
- **In a study.** A study saves `selected` by the keys of the values, as it saves a choice of one.
  Open leaves out a value that is gone, and warns of it (see
  [Versions of the state](../user-guide/saving-and-loading-state.md#versions-of-the-state)).
- **In a row.** A check list's choices are one above the other. With
  `orientation=Orientation.HORIZONTAL`, they are side by side (see
  [Choices in a row or a column](../user-guide/forms.md#choices-in-a-row-or-a-column)).

Each has its row view: `FormCheckListView` and `FormMultiComboBoxView`.

- **Qt** shows a check list as `QCheckBox`es, under a search field and a check-all box. Past ten
  choices, the list scrolls. A multi-combobox is a button with the list in its menu.
- **Textual** shows a `SelectionList`, or `Checkbox`es side by side. The check-all box shows a
  dash while partly checked. A multi-combobox is a collapsible, titled with its summary,
  which ends with "…" when it is cut.
- **The web** shows daisyUI check boxes. A multi-combobox is a daisyUI dropdown, which stays open
  while the focus is in it, also when the app changes the choice as the user checks a box.
  Escape closes it.
