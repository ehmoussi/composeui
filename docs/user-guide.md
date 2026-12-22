# User guide

This guide shows how to build an app with ComposeUI. It explains each feature,
and what each backend shows. To install ComposeUI and write a first window, read the
[README](../README.md) first. To use a widget, from a button to a 3D mesh, read its page in
[Widgets](widgets.md), which also has a catalog of screenshots. To see the features in complete
apps, read the [examples guide](examples-guide.md). To change ComposeUI itself, read the
[technical guide](technical-guide.md).

An example that defines a main view is an app on its own. Save it in a file, and run it with
`composeui run file.py`, or `uv run composeui run file.py` in a uv project. The app of
[Dashboards from a dataframe](user-guide/dashboards.md#a-first-dashboard) is in three blocks, to put
in one file. The test example of [Testing](user-guide/testing.md#test-a-component) uses the app of
another page.

An example that defines another view, such as `ResultsView`, does not run alone. To see the view,
make it a field of a main view: `results: ResultsView = cui.child(ResultsView)`.

A short example shows only the lines of a feature. A name that it does not define comes from an
earlier example of the page, or stands for something of your app, such as a view for `main_view`,
`chart` or `table`.

A command such as `uv run python -m examples.pipeform` runs an example app. The examples are
not in the package: run them from a clone of the repository (see
[Run an example](examples-guide.md#run-an-example)).

## Pages of this guide

- [Core concepts](user-guide/core-concepts.md)
  - [One import for the whole API](user-guide/core-concepts.md#one-import-for-the-whole-api)
  - [How ComposeUI maps to MVVM](user-guide/core-concepts.md#how-composeui-maps-to-mvvm)
  - [Views are reactive](user-guide/core-concepts.md#views-are-reactive)
  - [Signals inject arguments](user-guide/core-concepts.md#signals-inject-arguments)
  - [Studies](user-guide/core-concepts.md#studies)
- [Building views](user-guide/building-views.md)
  - [Define a view](user-guide/building-views.md#define-a-view)
  - [Child views](user-guide/building-views.md#child-views)
  - [Tooltips](user-guide/building-views.md#tooltips)
  - [Compose views from mixins](user-guide/building-views.md#compose-views-from-mixins)
  - [Structure an app](user-guide/building-views.md#structure-an-app)
  - [What to read next](user-guide/building-views.md#what-to-read-next)
- [Laying out views](user-guide/laying-out-views.md)
  - [Rows, columns, and grids](user-guide/laying-out-views.md#rows-columns-and-grids)
  - [Frame a layout](user-guide/laying-out-views.md#frame-a-layout)
  - [Fill the window's height](user-guide/laying-out-views.md#fill-the-windows-height)
  - [Enlarge a view](user-guide/laying-out-views.md#enlarge-a-view)
- [Forms](user-guide/forms.md)
  - [Forms and their fields](user-guide/forms.md#forms-and-their-fields)
    - [Help on a form row](user-guide/forms.md#help-on-a-form-row)
    - [A number's unit](user-guide/forms.md#a-numbers-unit)
    - [Choices in a row or a column](user-guide/forms.md#choices-in-a-row-or-a-column)
  - [Check a form](user-guide/forms.md#check-a-form)
- [Reactive methods](user-guide/reactive-methods.md)
  - [Why didn't my method run?](user-guide/reactive-methods.md#why-didnt-my-method-run)
  - [What counts as a change](user-guide/reactive-methods.md#what-counts-as-a-change)
  - [When a method runs](user-guide/reactive-methods.md#when-a-method-runs)
  - [What a method must not do](user-guide/reactive-methods.md#what-a-method-must-not-do)
  - [Errors in a method](user-guide/reactive-methods.md#errors-in-a-method)
  - [Slow work in a task](user-guide/reactive-methods.md#slow-work-in-a-task)
  - [Debug a method's inputs](user-guide/reactive-methods.md#debug-a-methods-inputs)
  - [Helpers that follow their inputs](user-guide/reactive-methods.md#helpers-that-follow-their-inputs)
  - [On each backend](user-guide/reactive-methods.md#on-each-backend)
- [Dashboards from a dataframe](user-guide/dashboards.md)
  - [A dashboard's main view](user-guide/dashboards.md#a-dashboards-main-view)
  - [A first dashboard](user-guide/dashboards.md#a-first-dashboard)
    - [Read the data in a task](user-guide/dashboards.md#read-the-data-in-a-task)
    - [Declare the filters](user-guide/dashboards.md#declare-the-filters)
    - [Show the rows that the filters keep](user-guide/dashboards.md#show-the-rows-that-the-filters-keep)
    - [Move a panel into its own view class](user-guide/dashboards.md#move-a-panel-into-its-own-view-class)
  - [Filters of a frame's columns](user-guide/dashboards.md#filters-of-a-frames-columns)
  - [Counts for a bar chart](user-guide/dashboards.md#counts-for-a-bar-chart)
  - [A frame in a table](user-guide/dashboards.md#a-frame-in-a-table)
  - [A file from a user](user-guide/dashboards.md#a-file-from-a-user)
  - [Download a frame](user-guide/dashboards.md#download-a-frame)
- [The main view](user-guide/main-view.md)
  - [The status bar](user-guide/main-view.md#the-status-bar)
  - [Status bar zones](user-guide/main-view.md#status-bar-zones)
  - [Notifications](user-guide/main-view.md#notifications)
  - [System notifications](user-guide/main-view.md#system-notifications)
  - [The app's icon](user-guide/main-view.md#the-apps-icon)
  - [Command-line options of your own](user-guide/main-view.md#command-line-options-of-your-own)
  - [The File menu and picking a file](user-guide/main-view.md#the-file-menu-and-picking-a-file)
- [Running work in threads](user-guide/threads.md)
  - [Job or task: which should you use?](user-guide/threads.md#job-or-task-which-should-you-use)
  - [Independent exports with jobs](user-guide/threads.md#independent-exports-with-jobs)
  - [Progress and canceling](user-guide/threads.md#progress-and-canceling)
  - [Run an external program](user-guide/threads.md#run-an-external-program)
  - [Reusable loading tasks](user-guide/threads.md#reusable-loading-tasks)
    - [A task of another view](user-guide/threads.md#a-task-of-another-view)
    - [Run the latest call only](user-guide/threads.md#run-the-latest-call-only)
    - [Show a task's state](user-guide/threads.md#show-a-tasks-state)
    - [Disable views while a task runs](user-guide/threads.md#disable-views-while-a-task-runs)
    - [Ask before a calculation is stopped](user-guide/threads.md#ask-before-a-calculation-is-stopped)
    - [Repeat a task](user-guide/threads.md#repeat-a-task)
  - [Data shared by the sessions](user-guide/threads.md#data-shared-by-the-sessions)
    - [Several frames in one value](user-guide/threads.md#several-frames-in-one-value)
  - [Services of the app](user-guide/threads.md#services-of-the-app)
  - [A limit on the jobs that run at once](user-guide/threads.md#a-limit-on-the-jobs-that-run-at-once)
  - [How jobs behave](user-guide/threads.md#how-jobs-behave)
- [Saving and loading state](user-guide/saving-and-loading-state.md)
  - [What a study leaves out](user-guide/saving-and-loading-state.md#what-a-study-leaves-out)
  - [What a session keeps](user-guide/saving-and-loading-state.md#what-a-session-keeps)
  - [React to New, Open and a restore](user-guide/saving-and-loading-state.md#react-to-new-open-and-a-restore)
  - [A main view with arguments](user-guide/saving-and-loading-state.md#a-main-view-with-arguments)
  - [Unsaved changes](user-guide/saving-and-loading-state.md#unsaved-changes)
  - [Autosave](user-guide/saving-and-loading-state.md#autosave)
  - [Versions of the state](user-guide/saving-and-loading-state.md#versions-of-the-state)
- [A SQLite model](user-guide/sqlite-model.md)
  - [Read and write rows](user-guide/sqlite-model.md#read-and-write-rows)
  - [The database in a study](user-guide/sqlite-model.md#the-database-in-a-study)
  - [Write from a job](user-guide/sqlite-model.md#write-from-a-job)
  - [A database shared by every session](user-guide/sqlite-model.md#a-database-shared-by-every-session)
    - [Filled once, read-only](user-guide/sqlite-model.md#filled-once-read-only)
    - [Record the app's users](user-guide/sqlite-model.md#record-the-apps-users)
- [Importing CSV data](user-guide/csv-import.md)
  - [A CSV table](user-guide/csv-import.md#a-csv-table)
  - [CSV files](user-guide/csv-import.md#csv-files)
  - [CSV URLs](user-guide/csv-import.md#csv-urls)
    - [A URL from a user](user-guide/csv-import.md#a-url-from-a-user)
  - [CSV dialect detection](user-guide/csv-import.md#csv-dialect-detection)
  - [A frame or a Parquet file](user-guide/csv-import.md#a-frame-or-a-parquet-file)
- [Translating the app](user-guide/translation.md)
  - [Checking the catalogs](user-guide/translation.md#checking-the-catalogs)
- [Running the app](user-guide/running-the-app.md)
  - [Backends](user-guide/running-the-app.md#backends)
    - [The composeui command](user-guide/running-the-app.md#the-composeui-command)
    - [Adapt the views to the backend](user-guide/running-the-app.md#adapt-the-views-to-the-backend)
  - [The app's look](user-guide/running-the-app.md#the-apps-look)
    - [Give the app its own colors](user-guide/running-the-app.md#give-the-app-its-own-colors)
    - [Let the user pick light or dark](user-guide/running-the-app.md#let-the-user-pick-light-or-dark)
    - [Change the look of the Qt app](user-guide/running-the-app.md#change-the-look-of-the-qt-app)
  - [The user's computer and browser](user-guide/running-the-app.md#the-users-computer-and-browser)
    - [Open folders, files and pages for the user](user-guide/running-the-app.md#open-folders-files-and-pages-for-the-user)
    - [Show a browser its own work](user-guide/running-the-app.md#show-a-browser-its-own-work)
    - [Show times in the user's time zone](user-guide/running-the-app.md#show-times-in-the-users-time-zone)
  - [Reloading the app on a change](user-guide/running-the-app.md#reloading-the-app-on-a-change)
  - [Logging](user-guide/running-the-app.md#logging)
  - [Web backend](user-guide/running-the-app.md#web-backend)
    - [How the web differs from a window](user-guide/running-the-app.md#how-the-web-differs-from-a-window)
    - [Serve the app to other users](user-guide/running-the-app.md#serve-the-app-to-other-users)
    - [How long sessions last](user-guide/running-the-app.md#how-long-sessions-last)
    - [Keep sessions on disk](user-guide/running-the-app.md#keep-sessions-on-disk)
    - [What the server refuses](user-guide/running-the-app.md#what-the-server-refuses)
    - [Change the server's limits](user-guide/running-the-app.md#change-the-servers-limits)
    - [A session per tab](user-guide/running-the-app.md#a-session-per-tab)
    - [Change the look of the web app](user-guide/running-the-app.md#change-the-look-of-the-web-app)
    - [Deploy behind nginx](user-guide/running-the-app.md#deploy-behind-nginx)
    - [Know the user behind a login proxy](user-guide/running-the-app.md#know-the-user-behind-a-login-proxy)
    - [Log the user out](user-guide/running-the-app.md#log-the-user-out)
- [Testing your app](user-guide/testing.md)
  - [Test the views](user-guide/testing.md#test-the-views)
  - [Test a component](user-guide/testing.md#test-a-component)
  - [Test a form](user-guide/testing.md#test-a-form)
  - [Test the jobs](user-guide/testing.md#test-the-jobs)
  - [Test a service](user-guide/testing.md#test-a-service)
  - [Test a download](user-guide/testing.md#test-a-download)
  - [Test with a model](user-guide/testing.md#test-with-a-model)
  - [Test on a backend](user-guide/testing.md#test-on-a-backend)
- [Using a coding agent](user-guide/coding-agents.md)
  - [Install the skill](user-guide/coding-agents.md#install-the-skill)
  - [Point the agent at the documentation](user-guide/coding-agents.md#point-the-agent-at-the-documentation)

```{toctree}
:hidden:

user-guide/core-concepts
user-guide/building-views
user-guide/laying-out-views
user-guide/forms
user-guide/reactive-methods
user-guide/dashboards
user-guide/main-view
user-guide/threads
user-guide/saving-and-loading-state
user-guide/sqlite-model
user-guide/csv-import
user-guide/translation
user-guide/running-the-app
user-guide/testing
user-guide/coding-agents
```
