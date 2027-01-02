---
name: web-security
description: "Invoke before adding or changing anything in ComposeUI's web backend that a browser reaches: a route, a method, a middleware, a response header, the session cookie, a form, an htmx attribute, a download or upload, or the page's scripts; and when reviewing such a change or asked whether the web backend is secure. Holds the CSRF and clickjacking rules taken from OWASP's cheat sheets, how to test them and the known gaps; its files list the defenses already in `webcore`, and the other OWASP cheat sheets to read, for uploads, XSS, CSP, headers, sessions, denial of service, deserialization and queries."
---

# Web Security

The web backend (`src/composeui/webcore/`) serves one main view per browser session,
behind a signed session cookie. Anything that cookie reaches is an attack surface: another
site can make the user's browser send requests that carry it (CSRF), or show the app in a
frame to steer the user's clicks (clickjacking).

The rules below come from two OWASP cheat sheets. Reread them when a change is not
covered here, or when this skill seems out of date:

- [Cross-Site Request Forgery Prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
- [Clickjacking Defense](https://cheatsheetseries.owasp.org/cheatsheets/Clickjacking_Defense_Cheat_Sheet.html)

## What OWASP asks, in short

**CSRF**, in OWASP's order:

1. Use the framework's built-in CSRF protection. Starlette has none.
2. Else add CSRF tokens to every state-changing request (synchronizer token, or a signed
   double-submit cookie bound to the session).
3. "If your software targets only modern browsers, you may rely on Fetch Metadata headers
   together with the fallback options." `Sec-Fetch-*` is in all major browsers since
   March 2023. ComposeUI's web page needs a modern browser anyway (htmx, daisyUI), so it
   takes this option.
4. Add at least one defense-in-depth layer: `SameSite` cookies, `Origin`/`Referer`
   verification, or user interaction.

Fetch Metadata rules:

- Reject unsafe methods (POST, PUT, PATCH, DELETE) when `Sec-Fetch-Site: cross-site`.
- Allow `same-origin`.
- Allow `same-site` only "if your threat model trusts sibling subdomains". ComposeUI does
  not: "same site" ignores the port, so any other server on `localhost` is same-site.
- Allow `none` only for user-driven top-level navigations.
- The fallback to `Origin`, then `Referer`, is "a mandatory requirement". Match the whole
  origin (scheme, host and port), so `example.org.attacker.com` fails.
- "Missing headers and `Origin: null` are not evidence of a same-origin request." With
  neither header, reject the request.
- "Do not use GET requests for state changing operations." If one must, protect it
  anyway: "If any state-changing operation in the application is reachable via a GET
  request, SameSite=Lax will not stop it."
- `SameSite` "is useful as a defense-in-depth control but it does not replace a proper
  CSRF defense". OWASP accepts it alone only when all its conditions hold. ComposeUI fails
  two of them: localhost shares a site with every other local server, and the cookie has
  no `__Host-` prefix.
- "Cross-Site Scripting (XSS) can defeat all CSRF mitigation techniques!" A script on the
  app's own page sends same-origin requests and can read any token.

**Clickjacking:**

- Send `Content-Security-Policy: frame-ancestors 'none'` unless framing is needed. It
  "must be configured as an HTTP Response Header, not in a `<meta>` tag."
- Also send `X-Frame-Options: DENY` for older browsers. A `<meta http-equiv>` copy is
  ignored. Never use `ALLOW-FROM`.
- Put the headers on every response, not only some pages. Proxies can strip them.
- `SameSite` and frame-busting scripts are not a defense on their own.

## Read the reference for the change

- **[defenses.md](defenses.md): what `webcore` already does,** and in which module. Find the rows of
  the code that you change before you change it, for example with
  `grep -n "downloads.py" .agents/skills/web-security/defenses.md`.
  For a new route, middleware or kind of file, read the whole table: the change can weaken a defense
  of another module. Change the row in the same commit when the defense changes.
- **[owasp.md](owasp.md): which other cheat sheet covers the area,** and what to check in ComposeUI.
  The rules above cover CSRF and clickjacking only. Read its row for the server's files, an upload,
  XSS, the policy (CSP), a header, the session cookie, denial of service, loaded state, a query, or
  an error.

To review a change, or to say whether the web backend is secure, read both files whole.

## Rules for a change

1. **Pick the method by effect.** A request that changes the session, a view, the model,
   or fires a signal, is a POST. GET, HEAD and OPTIONS only read, except a
   poll that names failed posts (rule 11). Never act on a query
   parameter of a GET (the old `GET /state?trigger=` did, and a link from another site
   fired Save). One exception: a page's load shows the page, the router's query and the views that
   the app names in `address_views` (`core/_views/address.py`), as its address asks. Any site can
   link there, so it sets only the views named, never a path, never a hidden or disabled tab, never
   a `/regex/` filter that the table doesn't have yet or didn't start with, and never a text past
   `MAX_ADDRESS_QUERY`. It emits only `Router.route_changed` and a large table's `ordered`: their
   callbacks must only show.
2. **A download that must act first** posts a form (as `cui-save` does): htmx can't start a
   download, and a link would be a GET. Or the app's code gives it with `MainView.download` in
   an htmx post or a job: the answers name a ticket, and the page fetches it with a GET that
   only reads.
3. **New routes need no CSRF code.** `SameOriginMiddleware` covers every unsafe method.
   Don't exempt a route from it. If a route must take cross-origin requests (a webhook, an
   API), stop and ask the user: OWASP wants it listed, authenticated, and secured with CORS.
4. **Don't add CORS** (`CORSMiddleware`, `Access-Control-Allow-*`) without the user's
   decision. Never a wildcard origin with credentials.
5. **Keep the middleware order** in `create_starlette_app`: `SecurityHeadersMiddleware`, then
   `HostCheckMiddleware`, then `BodySizeLimitMiddleware`, then `SameOriginMiddleware`, then
   `StalePageMiddleware`, then `UserHeaderMiddleware` (with `user_header` only), then
   `_SessionMiddleware`.
6. **Build HTML with `Html`, never an f-string.** Write the template in `Html(...)` and
   pass every value to `.format(...)`, which escapes it, attributes included. Return
   `Markup` from a function returning HTML, `Markup()` for nothing, and join parts with
   `Markup("").join`. Never wrap a text in `Markup(...)` yourself: only markup that is
   already safe, such as Markdown's. Keep Markdown's raw HTML off. If a feature must show
   HTML that a user or the model can set (raw HTML in Markdown, an HTML view), ask the user
   first, then clean it with `nh3.clean` and an allowlist of tags and attributes before you
   mark it safe. Don't build a request's URL or method in the page's script
   from attacker-controllable input (`location`, `window.name`, `document.referrer`,
   `postMessage`): that is client-side CSRF, which no server check stops.
7. **Don't weaken the cookie.** Keep `same_site="lax"` (or stricter), signed, and with no
   `Domain` shared with subdomains (`test_security.py` checks it).
8. **No code in the markup.** No `<script>` without `src`, no `on*=` handler, no `hx-on`, no `js:`
   value, no `hx-trigger` filter: the policy refuses them, and `page.js` gives htmx functions that
   run nothing (`NoCode`), also in an app that agrees to `eval`. Put the behavior in the page's
   scripts in `static/` (`page.js`, or `tables.js`, `charts.js`, `maps.js`, `scenes.js`,
   `meshes.js`, `widgets.js` for their domain), keyed on a `data-*` attribute. A script that makes
   an element for `htmx.process`, as `postTypedCopy` does, copies a fixed list of the server's
   attributes, and never takes one from a text that the user typed. A range slider's copy also has
   its two ends' positions, as `JSON.stringify` writes them. `test_no_markup_runs_code` checks the
   markup of the main views it lists.
9. **Don't frame the app**, not even from itself. If a feature needs a frame, ask the user
   first: it means `frame-ancestors 'self'` and `SAMEORIGIN` instead.

10. **The server enforces what the page shows.** HTML that disables or hides a control is not a
    check: a stale or crafted post from the same origin still arrives. Every post that acts finds
    its widget with `WebSession._acting`, which refuses it when `WebRenderer.takes_events` is false:
    an event, a file, Open's and Save's action. A request that only reads uses `_widget`
    (`tests/test_code_rules.py`). `_acting`, and `_known` for a request whose answer htmx reads,
    raise `FreedWidgetError` for a widget of a page that the session freed: the route answers with a
    reload (`freed_widget`), and the post acts on nothing. A new method of `WebSession` that acts,
    or reads the model, for a request calls `_check_not_ended` first, under the lock: another tab's
    Exit can end the session while the request waits (`SessionEndedError`). A renderer that
    overrides `takes_events`, as a table that still scrolls while disabled or a chart that asks for
    its points, checks each event in its `dispatch`. A dialog's renderer takes only the answers that
    its page can send (`WebDialogRenderer._answers`).
11. **Expect a post twice, late, or out of order.** `PostOrder` serves a page's posts in order and
    answers a number that it has seen with 204: don't repeat an effect. A page that got no answer to
    the end of an edit sends it again under a new number, with the first one's as `lost`:
    `PostOrder.take_over` tells whether that one came. It keeps up to 64 numbers that have not come
    yet, however far below the highest one: the post of a large upload arrives after hundreds of
    keys, a post each. The session numbers its answers to each page (`ANSWER_HEADER`), and the page
    shows them in this order: a route that answers fragments renders them inside
    `_answering(request)` and sends them with `_answered`, else its answer shows as it comes. A page
    names the answers that it lost (`LOST_HEADER`), and the session sends their widgets again. A
    poll names the posts that got no answer (`FAILED_HEADER`), and the server refuses from then on
    those that never came. This GET changes state, so the server refuses them only for a poll of its
    own origin (`is_same_origin`). See the `state-machines` skill. An event, a file or a Save that
    waited while a study opened is refused (`WebSession.studies_opened`).
12. **Check what a restored session names.** A saved state holds paths: the session owns a
    folder only after `_saved_uploads` checks that it is ComposeUI's: in the session folder's
    `uploads/`, in a reload's saved sessions' `uploads/`, or else in the process's own folder
    (`scratch_directory`). Never delete a path that a
    saved file gives without such a check. Within that folder, a field takes back an upload
    only after `_hold_saved_uploads` checks it too: a folder made for that kind of field (its
    widget id's last part), named by no other field, with no `..` and no link on the way.
    A path that the user copied from one field to another, or from a table's cell, is in
    the folder, but is not the field's own: its next upload would remove the other's file.
    `StudyOpening.read` unpacks and reads the data (`Model.data_reader`) before the views' state is
    checked: nothing changes until `finish`. An archive's error from the model's own reader is
    refused as an invalid study too.
13. **A posted field can hold any text.** Check an index (a row, a place in a list) with
    `is_index` (`webrenderer.py`) before `int`, then check its range. `isdigit` alone takes "²" and
    thousands of digits, which `int` refuses. For another number, such as `Content-Length`, catch
    the `ValueError`. Read JSON with `read_json` (`core/_json.py`), not `json.loads`: thousands of
    nested brackets raise a `RecursionError`, or overflow the thread's stack and stop the whole
    server.

## Testing

`tests/webcore/` (HTTP, `starlette.testclient`):

- Use `_Browser` (`support.py`), not a bare `TestClient`: it sends
  `Sec-Fetch-Site: same-origin`, as the app's own page does. A bare `TestClient` sends no
  such header, so its POSTs get 403, which is right for the refusal tests.
- A new unsafe route goes in `test_a_post_from_another_origin_is_refused`
  (`test_security.py`), which runs each route against every refused header set
  (`cross-site`, `same-site`, `none`, foreign and `null` `Origin`, foreign `Referer`, no
  header).
- A new kind of response goes in `test_every_response_carries_the_security_headers`
  (`test_security.py`).
- The test client names its server `testserver`, which the server refuses: give each client
  `base_url=LOCAL_SERVER` (`support.py`), as `_Browser` does. Code outside pytest that drives the
  app with a `TestClient`, such as `specs/log_out_traces.py` and the benchmarks, does the same.
- `test_every_view_text_is_escaped` (`test_renderer.py`) puts hostile text in every text
  field of each main view in `_MAIN_VIEW_TYPES`, then parses the page in each state of
  `_states` (dialogs open, a cell edited, a table searched and filtered). The text must
  show exactly as set: not as markup, and not escaped twice. A new widget fails
  `test_the_listed_main_views_show_every_web_renderer` until a listed main view shows it;
  text it shows only on demand needs a state in `_states`.

`tests/test_browser.py` (Chromium, `make browser-test`), for what only a browser shows:

- A cross-origin attack page must come from a **real second server** (`_serve(...)`) when
  it loads a subresource such as an `<iframe>`. Chromium's Local Network Access check
  blocks a local address in a page fulfilled by `page.route`, before the request reaches
  the app, so the test would pass without testing anything. A top-level form submission
  from a routed page does reach the app.
- Check that each security test fails without its defense: disable the middleware, run the
  test, restore. A security test that passes either way proves nothing.

## Known gaps

These are open, not oversights to fix silently. Raise them when a change touches them:

- **`--local` behind a proxy** (nginx, an SSH tunnel, a forwarded port) serves other people
  with no limit on an upload or a study. The server refuses the settings that a proxy needs
  (`user_header`, allowed host names), not the proxy's requests: a check of the
  `X-Forwarded-*`, `Forwarded` and `Via` headers was left to a later change.
- **Behind a reverse proxy,** the origin check compares with the `Host` the proxy forwards, which
  the app must allow (`allowed_hosts`). A proxy that sends its own `Host`, such as `127.0.0.1:8000`,
  turns the host check off: the server always answers an address. OWASP prefers a configured
  expected origin, and trusts `X-Forwarded-Host` only from known proxies. "Deploy behind nginx"
  (`docs/deploying/deploying-behind-a-proxy.md`) gives a tried configuration that keeps `Host` (with
  its port), `Origin`, `Referer` and `Sec-Fetch-*`, and forwards the scheme (`X-Forwarded-Proto`,
  trusted by uvicorn from `FORWARDED_ALLOW_IPS`).
- **No HTTPS, HSTS, or `__Host-` cookie prefix.** The app serves plain HTTP on
  `127.0.0.1` by default. OWASP lists HTTPS and HSTS as requirements of the Fetch Metadata
  approach for a deployed app, and `__Host-` needs `Secure`.
- **No `Vary: Sec-Fetch-Site, Origin`** on the responses. OWASP calls it operational, not
  a defense; the pages and fragments are `no-store` anyway (static files and icons are
  cached, but they don't depend on the request's origin).
- **No log-only mode** for the origin check, which OWASP suggests before enforcing on an
  existing deployment.
- **No synchronizer token.** OWASP's default; ComposeUI relies on option 3 above. A user
  who needs old browsers, or headers that a proxy strips, needs a token.
- **Formulas in a copy.** Ctrl+C on a large table (`selection_text`) copies the cells as
  they are, as tab-separated text that a spreadsheet takes: a pasted formula can run. Only the
  CSV exports escape them.
