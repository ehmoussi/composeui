# User guide

This guide shows how to build an app with ComposeUI. It explains each feature,
and what each backend shows. To install ComposeUI and write a first window, read the
[README](../README.md) first. To use a widget, from a button to a 3D mesh, read its page in
[Widgets](widgets.md), which also has a catalog of screenshots. To see the features in complete
apps, read the [examples guide](examples-guide.md). To serve a web app to other users, read
[Deploying](deploying.md). To change ComposeUI itself, read the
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

A command such as `uv run python -m examples.gallery` runs an example app. The examples are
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
    - [Change a default in a subclass](user-guide/building-views.md#change-a-default-in-a-subclass)
  - [Data of a view](user-guide/building-views.md#data-of-a-view)
  - [Child views](user-guide/building-views.md#child-views)
  - [Tooltips](user-guide/building-views.md#tooltips)
  - [Compose views from mixins](user-guide/building-views.md#compose-views-from-mixins)
  - [Structure an app](user-guide/building-views.md#structure-an-app)
  - [What to read next](user-guide/building-views.md#what-to-read-next)
- [Laying out views](user-guide/laying-out-views.md)
  - [Rows, columns, and grids](user-guide/laying-out-views.md#rows-columns-and-grids)
    - [Form fields in a narrow panel](user-guide/laying-out-views.md#form-fields-in-a-narrow-panel)
  - [Frame a layout](user-guide/laying-out-views.md#frame-a-layout)
  - [Fill the window's height](user-guide/laying-out-views.md#fill-the-windows-height)
  - [Enlarge a view](user-guide/laying-out-views.md#enlarge-a-view)
- [Forms](user-guide/forms.md)
  - [Forms and their fields](user-guide/forms.md#forms-and-their-fields)
    - [The end of an edit](user-guide/forms.md#the-end-of-an-edit)
    - [Help on a form row](user-guide/forms.md#help-on-a-form-row)
    - [Decimal numbers](user-guide/forms.md#decimal-numbers)
    - [A number's unit](user-guide/forms.md#a-numbers-unit)
    - [Choices in a row or a column](user-guide/forms.md#choices-in-a-row-or-a-column)
  - [Check a form](user-guide/forms.md#check-a-form)
    - [Values that a field refuses](user-guide/forms.md#values-that-a-field-refuses)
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
  - [The app's status](user-guide/main-view.md#the-apps-status)
  - [The app's icon](user-guide/main-view.md#the-apps-icon)
  - [The window's size](user-guide/main-view.md#the-windows-size)
  - [Command-line options of your own](user-guide/main-view.md#command-line-options-of-your-own)
  - [The File menu and picking a file](user-guide/main-view.md#the-file-menu-and-picking-a-file)
- [Running work in threads](user-guide/threads.md)
  - [Job or task: which should you use?](user-guide/threads.md#job-or-task-which-should-you-use)
  - [Independent exports with jobs](user-guide/threads.md#independent-exports-with-jobs)
  - [Progress and canceling](user-guide/threads.md#progress-and-canceling)
  - [Run an external program](user-guide/threads.md#run-an-external-program)
  - [Call a function in another process](user-guide/threads.md#call-a-function-in-another-process)
  - [A limit on the jobs that run at once](user-guide/threads.md#a-limit-on-the-jobs-that-run-at-once)
  - [How jobs behave](user-guide/threads.md#how-jobs-behave)
  - [More about threads](user-guide/threads.md#more-about-threads)
- [Tasks](user-guide/tasks.md)
  - [Reusable loading tasks](user-guide/tasks.md#reusable-loading-tasks)
  - [A task of another view](user-guide/tasks.md#a-task-of-another-view)
  - [Run the latest call only](user-guide/tasks.md#run-the-latest-call-only)
  - [Show a task's state](user-guide/tasks.md#show-a-tasks-state)
  - [Disable views while a task runs](user-guide/tasks.md#disable-views-while-a-task-runs)
  - [Ask before a calculation is stopped](user-guide/tasks.md#ask-before-a-calculation-is-stopped)
  - [Show a run sooner on the web](user-guide/tasks.md#show-a-run-sooner-on-the-web)
  - [Repeat a task](user-guide/tasks.md#repeat-a-task)
- [Runs on another machine](user-guide/remote-runs.md)
  - [Install ComposeUI HPC](user-guide/remote-runs.md#install-composeui-hpc)
  - [When to use ComposeUI HPC](user-guide/remote-runs.md#when-to-use-composeui-hpc)
  - [How a run works](user-guide/remote-runs.md#how-a-run-works)
  - [The views of ComposeUI HPC](user-guide/remote-runs.md#the-views-of-composeui-hpc)
  - [Requirements and limits](user-guide/remote-runs.md#requirements-and-limits)
  - [Next steps](user-guide/remote-runs.md#next-steps)
- [Data and services shared by the sessions](user-guide/shared-by-sessions.md)
  - [Data shared by the sessions](user-guide/shared-by-sessions.md#data-shared-by-the-sessions)
    - [Several frames in one value](user-guide/shared-by-sessions.md#several-frames-in-one-value)
  - [Services of the app](user-guide/shared-by-sessions.md#services-of-the-app)
- [Saving and loading state](user-guide/saving-and-loading-state.md)
  - [Write and read your own data without freezing the window](user-guide/saving-and-loading-state.md#write-and-read-your-own-data-without-freezing-the-window)
  - [What a study leaves out](user-guide/saving-and-loading-state.md#what-a-study-leaves-out)
  - [What a session keeps](user-guide/saving-and-loading-state.md#what-a-session-keeps)
  - [React to New, Open and a restore](user-guide/saving-and-loading-state.md#react-to-new-open-and-a-restore)
  - [React to a save](user-guide/saving-and-loading-state.md#react-to-a-save)
  - [A main view with arguments](user-guide/saving-and-loading-state.md#a-main-view-with-arguments)
  - [Unsaved changes](user-guide/saving-and-loading-state.md#unsaved-changes)
  - [Autosave](user-guide/saving-and-loading-state.md#autosave)
  - [Versions of the state](user-guide/saving-and-loading-state.md#versions-of-the-state)
- [A SQLite model](user-guide/sqlite-model.md)
  - [Read and write rows](user-guide/sqlite-model.md#read-and-write-rows)
  - [The database in a study](user-guide/sqlite-model.md#the-database-in-a-study)
  - [Write from a job](user-guide/sqlite-model.md#write-from-a-job)
  - [A database shared by every session](user-guide/sqlite-model.md#a-database-shared-by-every-session)
    - [A new version of the app](user-guide/sqlite-model.md#a-new-version-of-the-app)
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
  - [Reloading the app on a change](user-guide/running-the-app.md#reloading-the-app-on-a-change)
  - [Logging](user-guide/running-the-app.md#logging)
  - [More about running the app](user-guide/running-the-app.md#more-about-running-the-app)
- [The user's computer and browser](user-guide/users-computer-and-browser.md)
  - [Open folders, files and pages for the user](user-guide/users-computer-and-browser.md#open-folders-files-and-pages-for-the-user)
  - [Show a browser its own work](user-guide/users-computer-and-browser.md#show-a-browser-its-own-work)
  - [Show times in the user's time zone](user-guide/users-computer-and-browser.md#show-times-in-the-users-time-zone)
- [The app's look](user-guide/apps-look.md)
  - [Give the app its own colors](user-guide/apps-look.md#give-the-app-its-own-colors)
  - [Let the user pick light or dark](user-guide/apps-look.md#let-the-user-pick-light-or-dark)
  - [Change the look of the Qt app](user-guide/apps-look.md#change-the-look-of-the-qt-app)
  - [Change the look of the web app](user-guide/apps-look.md#change-the-look-of-the-web-app)
- [The web backend](user-guide/web-backend.md)
  - [How the web differs from a window](user-guide/web-backend.md#how-the-web-differs-from-a-window)
  - [A session per tab](user-guide/web-backend.md#a-session-per-tab)
- [Writing a JavaScript widget](user-guide/javascript-widgets.md)
  - [Draw a view with your script](user-guide/javascript-widgets.md#draw-a-view-with-your-script)
  - [Exchange values with the script](user-guide/javascript-widgets.md#exchange-values-with-the-script)
    - [Fields that the script changes](user-guide/javascript-widgets.md#fields-that-the-script-changes)
    - [Tell the app what the user did](user-guide/javascript-widgets.md#tell-the-app-what-the-user-did)
    - [Keep what the user did in the widget](user-guide/javascript-widgets.md#keep-what-the-user-did-in-the-widget)
  - [Put views of ComposeUI in the widget](user-guide/javascript-widgets.md#put-views-of-composeui-in-the-widget)
  - [Draw the field of a form row](user-guide/javascript-widgets.md#draw-the-field-of-a-form-row)
    - [Show a widget of ComposeUI on Qt and Textual](user-guide/javascript-widgets.md#show-a-widget-of-composeui-on-qt-and-textual)
  - [Draw the cells of a table](user-guide/javascript-widgets.md#draw-the-cells-of-a-table)
    - [Change the value of a cell](user-guide/javascript-widgets.md#change-the-value-of-a-cell)
  - [Serve the script's files](user-guide/javascript-widgets.md#serve-the-scripts-files)
    - [Ask for what the page refuses](user-guide/javascript-widgets.md#ask-for-what-the-page-refuses)
  - [Write the script in TypeScript](user-guide/javascript-widgets.md#write-the-script-in-typescript)
  - [Know what the page does with the widget](user-guide/javascript-widgets.md#know-what-the-page-does-with-the-widget)
  - [Share the widget in a package](user-guide/javascript-widgets.md#share-the-widget-in-a-package)
- [Testing your app](user-guide/testing.md)
  - [Test the views](user-guide/testing.md#test-the-views)
  - [Test a component](user-guide/testing.md#test-a-component)
  - [Test a form](user-guide/testing.md#test-a-form)
  - [Test the jobs](user-guide/testing.md#test-the-jobs)
  - [Test a download](user-guide/testing.md#test-a-download)
  - [Test on a backend](user-guide/testing.md#test-on-a-backend)
  - [More about testing](user-guide/testing.md#more-about-testing)
- [Testing services and models](user-guide/testing-services-and-models.md)
  - [Test a service](user-guide/testing-services-and-models.md#test-a-service)
  - [Test with a model](user-guide/testing-services-and-models.md#test-with-a-model)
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
user-guide/tasks
user-guide/remote-runs
user-guide/shared-by-sessions
user-guide/saving-and-loading-state
user-guide/sqlite-model
user-guide/csv-import
user-guide/translation
user-guide/running-the-app
user-guide/users-computer-and-browser
user-guide/apps-look
user-guide/web-backend
user-guide/javascript-widgets
user-guide/testing
user-guide/testing-services-and-models
user-guide/coding-agents
```
