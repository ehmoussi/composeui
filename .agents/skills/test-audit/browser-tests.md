# Browser tests (Playwright)

`tests/test_browser.py` serves the web app over uvicorn and drives it in headless
Chromium. The tests of the docs' images (`docs/_static/images.js`) open a file instead, without an
app. Browser tests are slow and opt-in, so the gate is stricter for them:

- **Only what a browser alone can show.** If the markup or the response proves it
  (an attribute, a fragment, an `HX-*` header, a status code), it belongs in
  `tests/webcore/` with the `TestClient`, even when the user only
  notices it in a browser: an `accept` attribute, an `aria-describedby` link, an
  OOB fragment. A browser test owns what happens after the response arrives: the
  scripts in `webcore/static/` (Alt+Shift shortcuts, keeping `aria-invalid` in step
  with a swapped log), htmx swaps leaving the focused field and its caret alone, a
  fragment fetching itself again (the status bar's auto-clear), the page loading
  nothing from another host.
- **Drive it like a user.** Find elements by label or role (`get_by_label`,
  `get_by_role`, the `footer` landmark), never by `cui-<number>` ids, which come
  from the order the views render in and change with the app. Act with
  `press_sequentially`, `press` and `keyboard.press`; `page.evaluate` that sets a
  value, dispatches an event or calls `htmx.ajax` supplies the event ordering the
  browser should produce. Use `page.evaluate` only to read what no locator exposes
  (a computed style, `typeof htmx`). Drop files and folders of the computer through
  Chromium's own drag (`Input.dispatchDragEvent` of a CDP session, the `_drop`
  helper), not a `DataTransfer` built in the page: that one holds no folder to read.
- **Wait on events, not time.** `expect(...)` assertions retry on their own; wrap
  an action that posts in `_posted(page)` to wait for the server's answer. No
  `time.sleep` or `page.wait_for_timeout`, nor `cui-<number>` locators
  (`tests/test_code_rules.py` refuses them). A test of a timeout derives its wait
  from the app's own setting (`_MESSAGE_TIMEOUT`), with a margin, rather than a
  bare number.
- **After Back or Forward, wait for the page, not only its address.** The page
  keeps no copies of past pages: `go_back` and `go_forward` return once the
  address changes, and htmx then reloads the page from the server. Expect what only
  the reloaded page shows. A next step that starts during the reload stops it:
  `test_back_leaves_the_runs_chosen_with_replace_in_one_step` checked the address
  only, and its `go_forward` failed on CI with `net::ERR_ABORTED`.
- **Fail on unhandled script errors.** Keep the context-wide `weberror` guard
  alongside the CSP guard in `_no_browser_error`. A test can pass its visible
  assertions while a swap handler throws. Check every page, including new tabs.
  An expected exception needs a narrow, explained allowance in its test, not a
  disabled guard. Do not reject every `console.error`: tests can deliberately
  fail a network request.
- **The real app, one session per test.** The `page` fixture opens a fresh browser
  context, so each test gets its own cookie and session; the server and browser
  are module-scoped and must stay stateless between tests. Configure the app
  through `setup_session` (as `_BrowserHelloApp` does), not by reaching into
  sessions. `page.route` may block or record requests to other hosts; never stub
  the app's own routes, which turns the test into a mock of the server.
- **One journey per contract.** Prefer one test that types, then checks the
  field, the caret and the swapped neighbours together, over several tests
  replaying the same setup. Never repeat a `TestClient` test in the browser.
- **Keep the guards.** New tests live in `tests/test_browser.py`, which is marked
  `browser` (`pytestmark`), skips without Playwright (`pytest.importorskip`) and
  skips without Chromium (the `browser` fixture). `make test` excludes the marker
  and CI runs them in its own `browser` job.

A skipped browser test proves nothing: when the regression proof needs one,
check the run reports it passed, not skipped, and break the script or renderer
it covers to show it fails.
