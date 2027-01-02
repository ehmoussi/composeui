# Technical guide

This guide explains how ComposeUI works and how to contribute to it. To build an app, read the
[user guide](user-guide.md) instead.

## Start here

- [Set up the repository](technical-guide/development.md#setup) for your first contribution.
- [Read the architecture](technical-guide/architecture.md) to see how the code fits together.
- [Extend ComposeUI](technical-guide/extending.md) with a widget or a backend, with an app's own
  Qt and Textual widgets, or with a widget or a backend from another package.

## Contents

<!-- Keep existing bookmarks next to the links to their new destinations. -->

- <a id="architecture" name="architecture"></a>
  [Architecture](technical-guide/architecture.md)
  - <a id="project-layout" name="project-layout"></a>
    [Project layout](technical-guide/architecture.md#project-layout)
  - [The core imports no backend](technical-guide/architecture.md#the-core-imports-no-backend)
  - [The registry](technical-guide/architecture.md#the-registry)
  - <a id="views-and-renderers" name="views-and-renderers"></a>
    [Views and renderers](technical-guide/architecture.md#views-and-renderers)
  - [Signals](technical-guide/architecture.md#signals)
  - [Reactive methods](technical-guide/architecture.md#reactive-methods)
  - [Functions in another process](technical-guide/architecture.md#functions-in-another-process)
  - [Shared data](technical-guide/architecture.md#shared-data)
  - [Services](technical-guide/architecture.md#services)
  - [View state](technical-guide/architecture.md#view-state)
  - [Temporary files and the exit](technical-guide/architecture.md#temporary-files-and-the-exit)
  - [A button click](technical-guide/architecture.md#a-button-click)
- <a id="design-of-the-web-backend" name="design-of-the-web-backend"></a>
  [Design of the web backend](technical-guide/web-backend.md)
  - [The web backend](technical-guide/web-backend.md#the-web-backend)
  - [A button click on the web](technical-guide/web-backend.md#a-button-click-on-the-web)
  - [Requests and updates](technical-guide/web-backend.md#requests-and-updates)
    - [The stream of an open page](technical-guide/web-backend.md#the-stream-of-an-open-page)
  - [Tables on the web](technical-guide/web-backend.md#tables-on-the-web)
  - [Widget ids](technical-guide/web-backend.md#widget-ids)
  - [Testing the web backend](technical-guide/web-backend.md#testing-the-web-backend)
  - [More about the web backend](technical-guide/web-backend.md#more-about-the-web-backend)
- [Sessions on the web](technical-guide/web-sessions.md)
  - [Reloaded pages](technical-guide/web-sessions.md#reloaded-pages)
  - [Cookies and the browser](technical-guide/web-sessions.md#cookies-and-the-browser)
  - [The user and Log out](technical-guide/web-sessions.md#the-user-and-log-out)
  - [Sessions on disk](technical-guide/web-sessions.md#sessions-on-disk)
- [The page's scripts](technical-guide/web-scripts.md)
  - [How the scripts load](technical-guide/web-scripts.md#how-the-scripts-load)
  - [Charts](technical-guide/web-scripts.md#charts)
  - [Maps, the text editor, and notifications](technical-guide/web-scripts.md#maps-the-text-editor-and-notifications)
  - [Widgets of an app's own script](technical-guide/web-scripts.md#widgets-of-an-apps-own-script)
  - [Listeners, tables, and types](technical-guide/web-scripts.md#listeners-tables-and-types)
- [The mesh view on the web](technical-guide/web-mesh-view.md)
- [Pages, dialogs, and the header on the web](technical-guide/web-pages-and-header.md)
  - [Pages, tabs, and dialogs](technical-guide/web-pages-and-header.md#pages-tabs-and-dialogs)
    - [Pages freed and built again](technical-guide/web-pages-and-header.md#pages-freed-and-built-again)
  - [The header, icons, and images](technical-guide/web-pages-and-header.md#the-header-icons-and-images)
- [File transfers on the web](technical-guide/web-file-transfers.md)
  - <a id="uploads-and-open" name="uploads-and-open"></a>
    [Uploads and Open](technical-guide/web-file-transfers.md#uploads-and-open)
  - <a id="downloads-on-the-web" name="downloads-on-the-web"></a>
    [Downloads on the web](technical-guide/web-file-transfers.md#downloads-on-the-web)
    - [Download steps](technical-guide/web-file-transfers.md#download-steps)
    - [Ticket lifetime and limits](technical-guide/web-file-transfers.md#ticket-lifetime-and-limits)
    - [Streaming](technical-guide/web-file-transfers.md#streaming)
    - [Why use POST and GET](technical-guide/web-file-transfers.md#why-use-post-and-get)
    - [Pages opened in a new tab](technical-guide/web-file-transfers.md#pages-opened-in-a-new-tab)
- <a id="reloading-on-a-change" name="reloading-on-a-change"></a>
  [Reloading on a change](technical-guide/reloading.md)
  - [Reloading on Qt](technical-guide/reloading.md#reloading-on-qt)
  - [Reloading on Textual](technical-guide/reloading.md#reloading-on-textual)
  - [Reloading on the web](technical-guide/reloading.md#reloading-on-the-web)
- [Extend ComposeUI](technical-guide/extending.md)
  - <a id="add-a-widget" name="add-a-widget"></a>
    [Add a widget](technical-guide/extending.md#add-a-widget)
  - [Give a view your own Qt and Textual widgets](technical-guide/extending.md#give-a-view-your-own-qt-and-textual-widgets)
    - [Put views in a widget of your own](technical-guide/extending.md#put-views-in-a-widget-of-your-own)
  - [Rules for a widget of your own](technical-guide/extending.md#rules-for-a-widget-of-your-own)
    - [Show the value that code sets](technical-guide/extending.md#show-the-value-that-code-sets)
    - [Take the user's change](technical-guide/extending.md#take-the-users-change)
    - [The names that you can use](technical-guide/extending.md#the-names-that-you-can-use)
  - <a id="add-a-widget-from-another-package" name="add-a-widget-from-another-package"></a>
    [Add a widget from another package](technical-guide/extending.md#add-a-widget-from-another-package)
    - [Move a web renderer to htmx 4](technical-guide/extending.md#move-a-web-renderer-to-htmx-4)
    - [Add scripts to a web renderer](technical-guide/extending.md#add-scripts-to-a-web-renderer)
    - [Show a 3D scene](technical-guide/extending.md#show-a-3d-scene)
  - <a id="add-a-backend" name="add-a-backend"></a>
    [Add a backend](technical-guide/extending.md#add-a-backend)
  - [Add a backend from another package](technical-guide/extending.md#add-a-backend-from-another-package)
- [Test your widget](technical-guide/testing-a-widget.md)
  - [Install the test tools](technical-guide/testing-a-widget.md#install-the-test-tools)
  - [Describe your widget](technical-guide/testing-a-widget.md#describe-your-widget)
  - [Describe a widget whose user selects rows](technical-guide/testing-a-widget.md#describe-a-widget-whose-user-selects-rows)
  - [What the tests check](technical-guide/testing-a-widget.md#what-the-tests-check)
  - [Write your own tests](technical-guide/testing-a-widget.md#write-your-own-tests)
- <a id="development" name="development"></a>
  [Development](technical-guide/development.md)
  - [Setup](technical-guide/development.md#setup)
  - [Commands](technical-guide/development.md#commands)
  - [Tests](technical-guide/development.md#tests)
    - [Where a test goes](technical-guide/development.md#where-a-test-goes)
    - [Run the tests](technical-guide/development.md#run-the-tests)
    - [Tests of threads and timers](technical-guide/development.md#tests-of-threads-and-timers)
    - [Growth and property-based tests](technical-guide/development.md#growth-and-property-based-tests)
    - [Coverage](technical-guide/development.md#coverage)
    - [TLA+ specs](technical-guide/development.md#tla-specs)
  - [Translations](technical-guide/development.md#translations)
  - [Styles of the web backend](technical-guide/development.md#styles-of-the-web-backend)
  - [Code style](technical-guide/development.md#code-style)
  - [More about development](technical-guide/development.md#more-about-development)
- [Documentation site, CI, and releases](technical-guide/docs-site-ci-and-releases.md)
  - [Documentation site](technical-guide/docs-site-ci-and-releases.md#documentation-site)
  - [Continuous integration](technical-guide/docs-site-ci-and-releases.md#continuous-integration)
  - [Release](technical-guide/docs-site-ci-and-releases.md#release)

```{toctree}
:hidden:

technical-guide/architecture
technical-guide/web-backend
technical-guide/web-sessions
technical-guide/web-scripts
technical-guide/web-mesh-view
technical-guide/web-pages-and-header
technical-guide/web-file-transfers
technical-guide/reloading
technical-guide/extending
technical-guide/testing-a-widget
technical-guide/development
technical-guide/docs-site-ci-and-releases
```
