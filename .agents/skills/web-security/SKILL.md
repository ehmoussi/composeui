---
name: web-security
description: "Invoke before adding or changing anything in ComposeUI's web backend that a browser reaches: a route, a method, a middleware, a response header, the session cookie, a form, an htmx attribute, a download or upload, or the page's scripts; and when reviewing such a change or asked whether the web backend is secure. Holds the CSRF and clickjacking rules taken from OWASP's cheat sheets, the defenses already in `webcore`, how to test them, the known gaps, and which other OWASP cheat sheet to read for uploads, XSS, CSP, headers, sessions, denial of service, deserialization and queries."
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

## Other OWASP references

The rules above cover CSRF and clickjacking only. For a change in another area, read the
cheat sheet that covers it first, then check the code against it. Nobody has audited
ComposeUI against these yet: each "What to check" is an open question, not a finding.

| Area of the change | Cheat sheet | What to check in ComposeUI |
| --- | --- | --- |
| The server's files (`server_roots`) | [Path Traversal](https://owasp.org/www-community/attacks/Path_Traversal), [Input Validation](https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html) | Every user sees the names in the roots: the app gives only folders they may see. A file can change between the check and the app's read (a link swapped in): an app that must not read outside the roots checks again as it opens the file. `text` holds the typed path as it is: read `path`. |
| Uploads: Open (`POST /_composeui/state`), `PickFileAction`, `FileUploadView`, a file path's `upload_folder` | [File Upload](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) | The size limits (`MainView.max_study_size` for Open, `MainView.max_upload_size` for the others, which a page checks first and names to the file's route as `too_large`). A larger limit means more disk for the uploads that arrive at once: `uploads.py` writes each one to the system's temporary folder as it arrives, and stops at the limit, or below `MainView.min_free_disk` (checked each MiB; a full disk gives the same refusal). No share per client yet: one client can take the room down to that floor. A server of one user (`--local`, or a `WebSettings.client` whose `multi_user` is False) has no size limit (`upload_limit`, `study_limit`): the page carries no `data-max-upload` and no `data-max-study`, and the routes and the middleware take any size. `min_free_disk` is still checked for an upload. Open checks it, for the file and for what it unpacks to, only on a server of several users whose `max_study_size` is above the default (`study_free_disk`): else it refuses only a study that the disk can't hold. Open keeps the file on the disk until the user answers its question, one per session at most (`WebSession._load_upload`). A study may unpack to 20 times the limit (`_UNPACKED_TIMES`). `WebApplication` refuses such a client with a `user_header` or allowed host names as it is built (also for an app served by `create_starlette_app` alone), and `run` with a `--host` that isn't a loopback address (`is_loopback`, no name looked up). A proxy that sends neither can't be detected, which the docs say. The body still goes to the disk before the route finds its widget, so a post to any widget's `/file` writes down to `min_free_disk`: the user's own disk. It also limits a form's text fields and part headers, which stay in memory, and its files to `MAX_UPLOAD_FILES` (100), whose sizes count together; only a `FileUploadView` with `multiple` takes more than one (`WebSession.pick_files`), and the page names a choice it keeps to the route as `too_large` or `too_many`, with its `count`. A `drop_area`'s drop goes through the same input and post as a choice (`page.js`), so it adds no route and no limit; the page names a drop it keeps as `one_file` (several files, no `multiple`) or `no_file` (a folder without a file of its types). A folder's walk stops at the first limit passed, `MAX_DROP_ENTRIES` entries read (Qt and Textual too), `MAX_UPLOAD_FILES` files or `max_upload_size`, named as `large_folder`, `folder_too_many` or `folder_too_large`, and sends base names only: keeping a folder's paths would need a check of each part (`..`, absolute, devices, names one folder can't hold apart). It reads no body that isn't multipart. Don't run `csv.Sniffer` on a large sample of a user's file: it holds the GIL, and its time grows with the square of the sample (18 s for 64 KiB). A study is a zip, which may lie about its sizes (zip bomb): `open_study` takes only the two members, stored or deflated (`zipfile` unpacks bzip2 and LZMA whole), unencrypted, and never reads one with `archive.read` (it unpacks the whole member first): a bounded read cuts a lying member, which then fails its CRC. A damaged archive is refused as an invalid study, never an uncaught error: `zipfile`'s `BadZipFile`, its `OSError` (Python 3.9, a directory before the file's start), `NotImplementedError` (a newer zip version) and `UnicodeDecodeError` (a member's name that can't be decoded), and a member placed before the file's start. The study's SQLite file comes from the user too, schema included: `DatabaseModel.open_data` refuses one not made as a new one is (`_schema`: tables' columns, other objects' SQL), runs its checks and migrations with `trusted_schema` off, and cuts them after `open_time_limit`. Tables' `CHECK` constraints aren't compared (they can't query, but can call costly functions such as `randomblob`). An upload's name (`_upload_name`) keeps letters, digits, `.`, `_` and `-`, at most 200 characters, never a hidden file's name or a Windows device's (`NUL.csv`). The files of a `multiple` choice keep their own names (`_own_name`), folders cut at `/` and `\`, when every system can hold them: at most 200 bytes, no `<>:"/\|?*` or control character, no leading dot, no trailing space or dot, no device's name; else `_upload_name`'s. Two names that one folder can't hold apart refuse the choice. With `upload_folder`, the user writes in the app's folder: under a name no file or cell holds (`_keep_in_folder`), never replacing a file; `min_free_disk` isn't checked there. |
| Any text a view shows, the page's scripts | [XSS Prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html), [DOM-based XSS](https://cheatsheetseries.owasp.org/cheatsheets/DOM_based_XSS_Prevention_Cheat_Sheet.html) | XSS defeats every CSRF defense. The policy refuses `hx-on:*`, `hx-vals='js:...'`, trigger filters (`[...]`) and `on*=` handlers; `page.js` does their work from `data-*` attributes and custom events (`enter-key`, `escape-key`, `activate`, `typed`). |
| Response headers, the page's scripts | [Content Security Policy](https://cheatsheetseries.owasp.org/cheatsheets/Content_Security_Policy_Cheat_Sheet.html) | `page_policy` (`headers.py`) on every response, `POLICY` unless the app agrees to more in `WebSettings.page_needs` (a `PageNeeds`: only sites that `_SITE` accepts, no path, space or `;`): scripts only from the app's files (`static/`: the page's scripts, htmx, uPlot, Cally, deck.gl, vtk.js; and the folder of each `WebWidget`, `WebCell` and `WebFiles`, whose scripts the app's developer or a package wrote), no inline script or handler, no `eval`; inline `style` attributes allowed (`style-src-attr`), `<style>` elements not. Icons add their own `default-src 'none'`. A violation shows only in the browser's console: `tests/test_browser.py` fails a test on one. |
| Response headers | [HTTP Headers](https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Headers_Cheat_Sheet.html) | `Strict-Transport-Security` once served over HTTPS (`nosniff` and `Referrer-Policy` are sent). |
| The session cookie, `SessionStore`, `session_ttl` | [Session Management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) | The cookie's `Secure` and `__Host-`; the idle timeout (1 hour), which a page's asks for other sessions' writes don't extend unless `MainView.keeps_live`; no absolute timeout; renewing the id (a session never changes users: `user_header` gives another user a new session). The cookie also holds the browser's id (`BROWSER_KEY`, `MainView.browser_id`), so it lasts `browser_ttl` (14 days by default), or `session_ttl` if longer, at most 400 days (`MAX_COOKIE_AGE`), while the session in it ends after `session_ttl`: a cookie kept longer opens no ended session. The id is a random value of its own, never the session id, so an app that shows it opens no session. With `session_per_tab`, the session id is in the tab's address instead, which a proxy's log or a copied link shows: it opens a session only with the cookie of the browser that made it (`_Entry.browser`, `_owner` in `routes.py`). |
| Sessions, chart images, jobs, uploads | [Denial of Service](https://cheatsheetseries.owasp.org/cheatsheets/Denial_of_Service_Cheat_Sheet.html) | Every cookie-less `GET /` builds a main view (and a model) in memory, up to `max_sessions`; nothing limits one client's share. Chart images (matplotlib) and jobs cost CPU per request. A page that follows a `shared` database asks every `FOLLOW_POLL_MS` (2 s) while it is open, under its session's lock: half a request a second per tab. An app limits its heavy jobs across sessions with `JobSlots` (`core/jobs.py`), first come first served; no share per session or client: one client can fill the line. Downloads not fetched yet hold up to `MAX_DOWNLOAD_BYTES` of memory per session. A stream (`StreamContent`) takes a thread and its writer's time while the browser reads it; `max_download_streams` limits them on the server, and `max_session_download_streams` per session, not per client: a client that opens many sessions can take them all. A table's `/regex/` filter runs in Python's `re` (not on Polars), which no timeout stops and which holds the GIL: every session waits. `WebSettings(filter_patterns=False)` or `COMPOSEUI_FILTER_PATTERNS=off` refuses them in `parse_filter`, the one place that all filters pass; a saved one is dropped on load. |
| Loading state, form values | [Deserialization](https://cheatsheetseries.owasp.org/cheatsheets/Deserialization_Cheat_Sheet.html), [Input Validation](https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html) | State is `json` structured by `cattrs`, never pickle. A study file is read with `read_json`, which refuses more than `MAX_NESTING` (900) levels, and `check_state_data` checks the state before anything changes. Keep it that way. |
| `SqliteDatabase` and model code | [Query Parameterization](https://cheatsheetseries.owasp.org/cheatsheets/Query_Parameterization_Cheat_Sheet.html) | Values go as query parameters; the one f-string query (`PRAGMA user_version`) passes through `int()`. |
| Errors, `--debug`, refused requests | [Error Handling](https://cheatsheetseries.owasp.org/cheatsheets/Error_Handling_Cheat_Sheet.html), [Logging](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) | No traceback reaches the browser, even with `--debug`. Whether to log the origin check's refusals. |

For a whole review, use
[OWASP ASVS](https://owasp.org/www-project-application-security-verification-standard/) Level 1 as
the checklist; the [OWASP Top 10](https://owasp.org/Top10/) is the overview.

## What `webcore` already does

| Defense | Where | What it does |
| --- | --- | --- |
| `SecurityHeadersMiddleware` | `headers.py` | Adds `Content-Security-Policy` (`page_policy`, with `frame-ancestors 'none'`) and `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: same-origin` (the app's own requests keep `Referer`, the origin check's fallback) to every response. Outermost middleware, so refusals get them too. |
| `HostCheckMiddleware` | `hosts.py`, `WebSettings.allowed_hosts`, `COMPOSEUI_ALLOWED_HOSTS` | Answers 400 to a request whose `Host` isn't `localhost`, an IP address, or a name the app allows (DNS rebinding: another site points its own name at the server, and its script's requests pass the origin check, which compares with that same `Host`). An IP address always passes: the attack needs a name that its site owns. The whole value must parse, a port of digits only, an IPv6 address in brackets: a value that mixes a served name with another is refused, never read in part. No zone (`%eth0`) in brackets, one final dot only. The variable's names add to the settings', and so does a name (not an address) given to `--host`; a value that isn't a name stops the app as it starts. `*` serves every name. The server logs a refusal at most once each `LOG_INTERVAL` (10 s), with the name without its port: a scan of many names can't fill the log, nor hide the name to add. Right inside `SecurityHeadersMiddleware`: a refused request reads no body and builds no session. The check stops a browser only: a program on the server's network can send any `Host`, so it grants nothing. |
| `BodySizeLimitMiddleware` | `limits.py` | Answers 413 to a body over `MAX_BODY_SIZE` (6 MiB), over `max_upload_size` plus 1 MiB on `/_composeui/widget/{id}/file`, or over `max_study_size` plus 1 MiB on `/_composeui/state` (no limit on these two on a server of one user, `upload_limit` and `study_limit`): by `Content-Length` before reading, else (chunked, or a length that `int` can't read) once the body read passes it. Starlette would otherwise spool a multipart body of any size to disk before the routes check `MainView.max_study_size` and `MainView.max_upload_size`. |
| Form limits | `limits.py` (`read_fields`), `uploads.py` (`receive_upload`) | Answers 400 to a form of more than `MAX_FORM_FIELDS` (1000) fields before it is parsed, and to a multipart form with more than 16 KiB of headers in a part. On Python 3.9, no version of Starlette or python-multipart refuses them: 4 MiB of empty fields, or 6 MiB of headers, took about 8 seconds of the event loop. Never call `request.form()` in a route: `read_fields` reads a form without a file, `receive_upload` one with files. |
| Session limit | `session.py` (`SessionStore.get_or_create`), `WebSettings.max_sessions` | At most `max_sessions` (1000) live, sessions being built included: a new browser then gets 503. A browser (a request whose `Accept` has `text/html`) gets a session only once the signed cookie came back (`_before_session` in `routes.py`), so one that keeps no cookie can't reload its page into new sessions without end. Full refuses new sessions rather than dropping old ones, so cookie-less requests can't push out a user's unsaved work. No limit per client yet (one client can still take every slot for `session_ttl`). With `session_idle`, idle sessions go to disk and free their slot: at most `max_saved_sessions` (10 000) there, each in a folder of its id under a `mkdtemp` folder (only its owner reads it), so cookie-less requests can fill at most that much disk. With `session_folder`, the saves go to that folder instead, within the same `max_saved_sessions`, the stop's saves included: each session's folder is made with mode 0700, whatever the folder's own mode. Their path uploads go to the folder's `uploads/` (mode 0700), and `_saved_uploads` owns only a directory there. The server refuses a folder that holds files of something else (`claim`), and removes only the names it gives (a session id, alone or with `.partial`, `uploads/composeui-*`), so a folder given by mistake loses no data; `min_free_disk` is checked on the temporary folder, where a file arrives, not on the session folder. |
| `SameOriginMiddleware` | `origin.py` | Answers 403 to any method outside `SAFE_METHODS` (GET, HEAD, OPTIONS) unless `is_same_origin`: `Sec-Fetch-Site` must be `same-origin`; without it, `Origin`, then `Referer`, must equal the request's own origin (`URL(scope=scope)`: scheme plus `Host`); with none, refused. |
| `SameSite=Lax` cookie | `webapplication.py` (`_SessionMiddleware`) | Defense in depth: no session cookie on cross-site POSTs. The class writes the cookie itself, with Starlette's `security_flags`: once a request changed it, or to renew it after a minute while its session goes on, on a `no-store` answer only. It never puts back one of the last 10 000 that an answer replaced. |
| Login proxy's user | `users.py`, `routes.py` (`_user`), `session.py` (`SessionStore._entry`) | With `WebSettings.user_header`, `UserHeaderMiddleware` answers 403 to a request whose header names no single UTF-8 user, or that has two of the name's or the email's header (`user_name_header`, `user_email_header`), after the origin check. A missing, empty or non-UTF-8 name or email is None, never a refusal. Only `User.id` keys the sessions; the name and the email are for display, and nothing grants access by them. Each store entry keeps its user: a request of another user never gets it, nor wakes or waits for it, and a saved session keeps its user in a file beside it (`USER_NAME`). The cookie's browser id is kept with a digest of its user (`BROWSER_USER_KEY`), never the name: the cookie is signed, not encrypted. The server trusts the headers: only the proxy may reach it, and the proxy replaces the browser's headers. |
| The browser's time zone | `timezone.py` | `TIME_ZONE_COOKIE` is set by the page's script, so it is neither signed nor `HttpOnly`: a wrong one only shows its own browser other hours. `browser_time_zone` takes only the characters of an IANA name, at most 64, with no `.`, before `ZoneInfo` opens a file or a module of that name, and takes an unknown one as none. The address that `ask_time_zone` writes in its page is the request's own path and query, escaped. |
| Log out | `routes.py` (`log_out`, `_leave`), `WebSettings.logout_url` | The entry posts (`POST /_composeui/log-out`), as it runs the app's `MainView.on_log_out`; without `logout_url` the route answers 404. The next answer that runs the session's pending work sends the page to the app's own address only (`HX-Redirect`, or a 303 for a page's load), which `WebSettings` checks: a path (not `/\`, which a browser reads as `//`) or an `http` or `https` URL, printable ASCII, no space, so no header injection and no `javascript:`. The page that ended its own session is sent to that same address again by the answer to an event, Open, a file, a poll or a fragment that finds no session, by its page id and its user (`SessionStore.left_for`): the network can have lost the first answer. The store keeps the address for `session_ttl`, a minute at least, and past 10 000 pages forgets the oldest ones that left more than a minute ago. The id is random, and grants nothing but that address, which the server noted. Another user of the same browser gets what a page without a session gets, such as a reload: the address would log them out. The Save of the page that left gets that same address in a `Refresh` header (`_goes_on`), as `form-action` stops a redirect to another site. |
| Download names | `routes.py` (`_attachment`) | A download's `Content-Disposition` names the file twice: a fallback of printable ASCII without `"` or `\`, quoted, and `filename*` with every other character percent-encoded (RFC 5987). An app's `export_filename` can hold any text: no control character reaches the header (uvicorn would refuse it, failing the download), and no quote ends the name early. |
| Formulas in CSV exports | `_views/tables.py` (`_csv_text`), `dashboard.py` (`_formulas_escaped`) | A table's Export CSV (`csv_chunks`) and `frame_content` write a header or a text that starts with `=`, `+`, `-`, `@`, a tab, a line break or a full-width `＝`, `＋`, `－` or `＠` after a `'`, and such a character after a `;` or a carriage return too (`CUT_FORMULA`): a spreadsheet whose lists take `;`, as in France, cuts a line there, quotes ignored (OWASP: separators start a new cell), and pandas writes a lone carriage return outside quotes before Python 3.12 ([CSV Injection](https://owasp.org/www-community/attacks/CSV_Injection)): a `shared` database's cells come from other users. Numbers stay as they are, in a pandas object or category column too, whose texts alone pandas' `.str` reads. `frame_content` runs the regex of `CUT_FORMULA` only in a column with a cut: pandas runs it on every row. Excel can drop the `'` when it saves the file again (OWASP), and a spreadsheet that cuts at another character the user chose, such as a tab, isn't covered. `csv_escapes_formulas` and `escapes_formulas=False` keep the exact values. |
| Pages of an older version | `stale.py` | A 404 or 405 of a page of another version (`VERSION_HEADER`, or htmx's request naming none) becomes a reload (`HX-Refresh`). A form's post that the browser follows gets a notice page (409), whose link back goes to the `Referer`'s path only when the `Referer` has the request's own origin, never `//host` or `/\host`; else `/`. Inside `SameOriginMiddleware`, so another site's post is refused first. The page names a digest of the version, not the version. |
| No state change on GET | `routes.py` | Save and Save As post the page's hidden `cui-save` form to `POST /_composeui/state/download`, which fires the action, then answers the file. That answer also sets a cookie that the page's script reads (`SAVED_COOKIE`, `SameSite=Strict`, not `HttpOnly`): it names the page's id, which `order.post_of` checks first, and holds Save's post number, nothing secret. `GET /_composeui/state` only downloads. One GET changes state: a poll that names failed posts (`FAILED_HEADER`, rule 11 below). While a job holds the database and waits for the page, Save answers 204 with a notification, and the GET the notice page (409, `BUSY_MESSAGE`): neither marks the study as saved. |
| Escaped output | `webrenderer.py`, `_renderers/`, `page.py` | HTML is built with `markupsafe.Markup`: `Html(template).format(...)` (`markup.py`), a `Markup` that reads its template once, escapes every argument that isn't `Markup` itself, as `Markup.format` does, `hx-vals` JSON included. `Html.format_each` fills a template of one field once for each value, each value escaped too, as a table's rows of plain text do. Markdown renders with `{"html": False}`, its output marked safe. `test_the_web_backend_builds_its_html_with_markup` refuses an HTML f-string, `html.escape` or a `Markup` template there, and `test_a_template_writes_what_markup_writes` checks that `Html` escapes as `Markup.format` does, and `test_a_template_of_one_field_written_for_each_value_writes_their_formats_joined` that `format_each` writes what a `format` of each value does. |
| Passwords | `WebPasswordInputRenderer`, `PasswordInputMixin` | No answer holds the `text` of a `PasswordInputView` (OWASP ASVS 5.0, 14.2.6): the page says only that the app has one (`data-entered`), and `page.js` keeps what the user typed through a swap. No study, saved session, `repr`, address (`address_views` refuses it) or log of the signals (`View._hides_text`) holds it. The field asks for `autocomplete="new-password"`, as browsers ignore `off` there and fill in a password saved for another app of the same address. The server keeps it in memory until the app or the user empties it, New, Open, the session's end, or its save to disk. A view of a package's script gets the fields of its view: don't draw a password with one. Four tests type a password in the real field and search all that leaves the app: `test_the_page_never_gets_a_password_and_says_that_the_app_has_one` (each answer and its headers), `test_a_password_is_never_in_the_page_s_markup_its_address_nor_the_browser_s_storage` (the browser), `test_a_password_typed_is_in_no_log_no_repr_no_study_and_no_saved_session` (each backend), and `test_a_session_saved_on_disk_leaves_a_password_out`. A new output of the app, such as a log or a file, goes in one of them. |
| Unguessable cookie | `webapplication.py` | Signed with a per-process `secrets.token_urlsafe(32)` key; a `--reload` server's processes share one, made by the process `run` starts and passed in their environment, so the sessions they save survive their restarts. With `session_folder`, the key is the folder's `secret-key` (mode 0600, made once, under the folder's lock), and an empty one stops the server rather than sign with it. Anyone who reads the folder can sign any cookie, and reads what the users entered. The idle timeout (`session_ttl`) counts the time that no server ran, from the last request, which its save holds (one unreadable counts from the save's time). A cookie signed later than the clock (a clock set back between servers) is taken, the key still checked: a longer timeout for the saved sessions was declined, as the cookie is the only credential until there is a login. Each takes it out of its environment before it runs the app's code: a program that the app starts, which could show its environment to a user, doesn't inherit it. Widget ids are guessable, and equal in each session of an app for a view in a field (`FieldIds`), so they only resolve inside their own session (`RenderTarget.renderers`), which never gives one id to two views. A link that reads a view's file (a table's CSV, the text of its copied rows, a console's text, a chart's image) names its page's session (`session=`): its route answers 404 to a link without it or with another (`_named_session`). A saved session opens only under an id of the form `SessionStore.get_or_create` makes, its directory's name. |
| Icon files | `routes.py` (`_ICON_HEADERS`) | `default-src 'none'` and `nosniff`: an SVG opened on its own runs no script. |
| Image files | `routes.py` (`_PICTURE_HEADERS`), `WebImageRenderer` | An `ImageView`'s route answers its own session only, at the digest of the current content, and only what starts as an image (`_image_media_type`). `default-src 'none'` and `nosniff`, so an SVG opened on its own runs no script. `private` cache: a shared proxy keeps no copy. `image` is never loaded from a study. |
| Downloads | `downloads.py`, `routes.py` (`download`, `open_url`) | `MainView.download` runs the app's code in a POST (a click) or a job's callback, never in the GET: `GET /_composeui/download/{ticket}` only hands over a file kept under a ticket of 128 random bits, of its own session; the answers stop naming it at its first fetch, and it goes `FETCHED_TTL` later. A `StreamContent` is the exception: the first GET takes its ticket and runs its writer, which `content` made in the POST or the job from what it read there; a `HEAD` doesn't take it. The writer reads no view, a rule of the app's that nothing enforces (see "Downloads on the web" in the technical guide). Without the session it answers 404, not a redirect. A session keeps at most `MAX_DOWNLOADS` files, `MAX_DOWNLOAD_BYTES` of bytes in memory, for `DOWNLOAD_TTL`; a file the app wrote (a `Path`) stays on its disk and doesn't count. The name goes through `_attachment`. `MainView.open_url` keeps an `OpenedUrl` under a ticket of the same store: `GET /_composeui/open/{ticket}` only answers a 303 to that URL, which only the app's code gave (`http` or `https`, `check_url`), so a link can't send the tab anywhere else; `Referrer-Policy` keeps the app's address from that site, and the page opens the tab without `opener`. Each route takes only its own kind of ticket (`take`, `take_url`): a file's ticket on the open route, or a URL's on the download route, gives 404 and leaves the ticket as it was. |
| The server's files (`server_roots`) | `serverfiles.py`, `_ServerFiles` in `_renderers/files.py` | A file, folder or save path field, or a table's file path cell, with `server_roots` lists files (or folders) of the server. The page posts an item's name, never a path; the session knows the folder shown. `item_path` refuses a name with a separator, `.`, or a hidden one (starting with a dot), then resolves it (`strict`, links and `..`) and refuses it outside the resolved roots; a NUL character, a missing item and a loop of links are refused too. A file picked must have one of the field's extensions; a folder field picks only the folder shown (`browse-choose`), and a file field refuses that event. A save field picks the folder shown with a typed name that `is_item_name` accepts, never a folder or a link out of the roots, and asks before replacing a file (`browse-replace`). A listing reads at most `MAX_ITEMS` items. Such a field or cell refuses an upload, which its page never sends (`takes_upload`, `file_path_cell`): a crafted one would write in `upload_folder`. On the web, `path` is `None` for a typed path outside the roots (`is_within_roots`), so an app reading `path` stays inside them, and a table refuses a cell's path typed outside them (the cell keeps its text). `tests/webcore/test_files.py` sends crafted names (`..`, absolute paths, links out, NUL); break a check and one of them fails. |
| Widget files and values | `widgetfiles.py`, `core/_files.py` (`folder_file`), `_renderers/webwidget.py` | `GET /_composeui/widget-files/{key}/{name}` answers without a session: only a file of the folder of a `WebWidget`, a `WebCell` or a package renderer's `WebFiles` (`pagefiles.py`; once Python builds it, shown or not), of a suffix of `WIDGET_SUFFIXES` (no `.html`), never a hidden file, nor a path or a link out of the folder. `nosniff`; a file that isn't a script adds `default-src 'none'`. A value that the script posts goes only to a `JS_TWO_WAY` field, must give the same JSON again once converted to the field's type, and passes the field's validator. It emits only a signal marked `JS_EVENT`, with a value checked in the same way; no validator limits it, so the app's callback does. A `WebCell`'s value goes to the page as JSON in `data-value`, escaped by `Html`. In an `editable` column, the script posts a value too (`_set_cell` in `_renderers/tables.py`): checked as a `JS_TWO_WAY` one, and only for a row shown, found by the name that the server gave it, whose cell and table are enabled. |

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
8. **No code in the markup.** No `<script>` without `src`, no `on*=` handler, no `hx-on`, no
   `js:` value, no `hx-trigger` filter: the policy refuses them, and htmx runs without
   `allowEval`. Put the behavior in the page's scripts in `static/` (`page.js`, or `tables.js`,
   `charts.js`, `maps.js`, `meshes.js`, `widgets.js` for their domain), keyed on a `data-*`
   attribute. A script that makes an element for `htmx.process`, as `postTypedCopy` does,
   copies a fixed list of the server's attributes, and never takes one from a text that the
   user typed. A range slider's copy also has its two ends' positions, as `JSON.stringify`
   writes them. `test_no_markup_runs_code` checks the markup of the main views it lists.
9. **Don't frame the app**, not even from itself. If a feature needs a frame, ask the user
   first: it means `frame-ancestors 'self'` and `SAMEORIGIN` instead.

10. **The server enforces what the page shows.** HTML that disables or hides a control is not a
    check: a stale or crafted post from the same origin still arrives. Every post that acts
    finds its widget with `WebSession._acting`, which refuses it when `WebRenderer.takes_events`
    is false: an event, a file, Open's and Save's action. A request that only reads uses
    `_widget` (`tests/test_code_rules.py`). `_acting`, and `_known` for a request whose answer
    htmx reads, raise `FreedWidgetError` for a widget of a page that the session freed: the route
    answers with a reload (`freed_widget`), and the post acts on nothing. A new method of
    `WebSession` that acts, or reads the model, for a request calls `_check_not_ended` first, under
    the lock: another tab's Exit can end the session while the request waits
    (`SessionEndedError`). A renderer that overrides `takes_events`, as a table that still scrolls
    while disabled or a chart that asks for its points, checks each event in its `dispatch`.
11. **Expect a post twice, late, or out of order.** `PostOrder` serves a page's posts in order
    and answers a number that it has seen with 204: don't repeat an effect. A page that got no
    answer to the end of an edit sends it again under a new number, with the first one's as
    `lost`: `PostOrder.take_over` tells whether that one came. It keeps up to 64 numbers that
    have not come yet, however far below the highest one: the post of a large upload arrives
    after hundreds of keys, a post each. The session numbers its answers to each page
    (`ANSWER_HEADER`), and the page shows them in this order: a route that answers fragments
    renders them inside `_answering(request)` and sends them with `_answered`, else its answer shows
    as it comes. A page names the answers that it lost (`LOST_HEADER`), and the session sends
    their widgets again. A poll names the posts that got no answer (`FAILED_HEADER`), and the server
    refuses from then on those that never came. This GET changes state, so the server refuses them
    only for a poll of its own origin (`is_same_origin`). See the `state-machines` skill.
12. **Check what a restored session names.** A saved state holds paths: the session owns a
    folder only after `_saved_uploads` checks that it is ComposeUI's: in the session folder's
    `uploads/`, in a reload's saved sessions' `uploads/`, or else in the process's own folder
    (`scratch_directory`). Never delete a path that a
    saved file gives without such a check. Within that folder, a field takes back an upload
    only after `_hold_saved_uploads` checks it too: a folder made for that kind of field (its
    widget id's last part), named by no other field, with no `..` and no link on the way.
    A path that the user copied from one field to another, or from a table's cell, is in
    the folder, but is not the field's own: its next upload would remove the other's file.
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
