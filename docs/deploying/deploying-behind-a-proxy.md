# Deploying behind a proxy

A reverse proxy gives the app HTTPS, and it can log the users in. These sections use the server's
settings, such as `session_ttl` and `allowed_hosts`, which
[Serving the app to other users](serving-the-app.md) explains.

## Deploy behind nginx

The app serves plain HTTP. To give other users the app over HTTPS, put it behind a reverse proxy
such as [nginx](https://nginx.org/), which holds the certificate. Run the app as one process, on its
default address `127.0.0.1:8000`, so that only the proxy reaches it. Allow the name that the users
open, as [What the server refuses](serving-the-app.md#what-the-server-refuses) explains. Without it,
the server refuses every request that nginx sends (400):

```bash
COMPOSEUI_ALLOWED_HOSTS=app.example.org python app.py --backend web
```

If you do not trust all the users, also refuse the regular expressions of table filters:

```bash
COMPOSEUI_ALLOWED_HOSTS=app.example.org COMPOSEUI_FILTER_PATTERNS=off python app.py --backend web
```

Keep the process running with your service manager, for example a systemd service. In a
systemd service, set each variable with an `Environment=` line, such as
`Environment=COMPOSEUI_ALLOWED_HOSTS=app.example.org`. Then give nginx a `server` block such
as this one:

```nginx
server {
    listen 443 ssl;
    server_name app.example.org;
    ssl_certificate /etc/ssl/app.example.org.pem;
    ssl_certificate_key /etc/ssl/app.example.org.key;

    client_max_body_size 6m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        add_header Strict-Transport-Security "max-age=31536000" always;
    }
}
```

Each line keeps a part of the app working:

- **`proxy_set_header Host $http_host`** gives the app the address that the browser used,
  with its port. The app must allow its name, here `app.example.org`. Without this line, nginx
  sends `127.0.0.1:8000`, an address that the server always answers: it can then no longer
  refuse another site's name. With `$host`, the port is lost. In both cases, the server refuses
  the actions of a browser that sends only an `Origin` header (403), because the origin does
  not match the address that the app sees. Browsers send `Sec-Fetch-Site` only over HTTPS and
  to `localhost`, so on plain HTTP this applies to every action.
- **`proxy_set_header X-Forwarded-Proto $scheme`** tells the app that the browser used
  HTTPS. The server reads it only from the addresses in the `FORWARDED_ALLOW_IPS`
  environment variable, `127.0.0.1` by default. If nginx runs on another machine, set this
  variable to its address.
- **`client_max_body_size 6m`** lets a study or a file of up to 5 MiB through. nginx's own
  limit is 1 MiB: above it, nginx refuses Open and the file inputs (413) before the app
  sees the request. With a larger `max_upload_size` or `max_study_size`, set this limit to the
  larger of the two plus 1 MiB. Never start an app behind nginx with `--local`, which removes the
  app's own limits.
- **`Strict-Transport-Security`** makes the browser use HTTPS for the site from then on. The
  session cookie has no `Secure` flag, so serve the app over HTTPS only. Redirect plain
  HTTP to HTTPS in a `server` block of its own.

While a job runs for more than 2 seconds, and with a `shared` database, each open page keeps a
request open (`/_composeui/events`), through which the server tells it when something changed. nginx
needs no line for it: the answer asks nginx not to keep the messages, and the server writes one
every 15 seconds. Another proxy can need a setting to pass the messages on as they come. If it keeps
them, the pages still work: they ask the server by themselves, every 2 seconds for a `shared`
database.

Each of these requests takes two of nginx's `worker_connections`, and one of the files that the
app's process can open. The app keeps at most 1,000, and never more than half of its files: the
pages past them ask by themselves. For more than 500 pages open at once, raise both limits:
`LimitNOFILE=` in a systemd service, and `worker_connections` in nginx.

Over HTTP/1.1, a browser opens at most 6 connections to one address, for all its tabs, and each app
keeps at most 3 of them for these requests. Two apps at one address can thus take all 6, and their
pages then wait. Serve such an address over HTTP/2, which has no such limit: add `http2 on;` to the
`server` block (nginx 1.25.1 or later), or write `listen 443 ssl http2;`.

nginx passes the `Origin`, `Referer`, and `Sec-Fetch-*` headers on as the browser sent
them. Do not remove them: the server needs them to accept the app's own requests.

Let the app's own error answers pass too: do not set `proxy_intercept_errors on`. The app marks its
404 with a header. Without this mark, a page takes a 404 for a proxy's whose server is gone, and
says that the server doesn't answer.

The app has no login. To ask for a password, add these lines to the `location` block:

```nginx
        auth_basic "Pipes";
        auth_basic_user_file /etc/nginx/app.htpasswd;
```

Then add a user to the file. `openssl` asks for the user's password:

```bash
printf "ada:%s\n" "$(openssl passwd -apr1)" >> /etc/nginx/app.htpasswd
```

nginx then asks for a user and a password before the first page, and the browser sends
them with each of the app's requests. Each user still gets their own session in each
browser. To tell the app which user is logged in, see
[Know the user behind a login proxy](#know-the-user-behind-a-login-proxy).

## Know the user behind a login proxy

The app can take the user from a login proxy in front of it. The proxy logs the user in, with
a password, OIDC or SAML2, and names the user in a header of each request. Set the header's
name in `user_header`. Many proxies also give the user's name and email in headers of their own:
set those names in `user_name_header` and `user_email_header`. Read the user in `MainView.user`,
a `User`, for example to label the records that each user writes with `user.id`, or to greet
them by their name:

```python
import composeui as cui


@cui.define_view
class GreetingView(cui.MainView):
    hello: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        if self.user is None:
            self.hello.text = "Hello"
        else:
            self.hello.text = f"Hello, {self.user.name or self.user.id}"


if __name__ == "__main__":
    cui.run(
        GreetingView,
        web_settings=cui.WebSettings(
            user_header="Remote-User",
            user_name_header="Remote-Name",
            user_email_header="Remote-Email",
        ),
    )
```

A `User` has three attributes:

- **`id`**: the user, as `user_header` names them, such as a login name or an email address.
  Only the id tells users apart.
- **`name`**: the user's name for display, from `user_name_header`, or None.
- **`email`**: the user's email address, from `user_email_header`, or None.

Never grant access by `name` or `email`. A user can often change both at the identity provider,
and the provider may not have checked the email. Use `id`. To keep a list of the app's users in
a database, see [Record the app's users](../user-guide/sqlite-model.md#record-the-apps-users).

With `user_header`, the server works as follows:

- **Each request names its user.** The server answers 403 to a request without the header, with
  an empty one, with two of them, or with a name that isn't UTF-8. A missing line in the
  proxy's configuration shows at the first page.
- **The name and the email can be missing.** A request without the name's or the email's
  header, or with an empty value, or with one that isn't UTF-8, gives None. A request with two
  of one of these headers gets 403, as for two users.
- **Each user gets their own sessions.** A session belongs to the user that it was made for.
  When another user logs in to the same browser, that user gets a new session, and the page of
  the previous user's session reloads. A session saved to disk (`session_idle`,
  `session_folder`, `--reload`) opens for its own user only. A server without `user_header`
  opens none of the sessions that users saved.
- **Each user of a browser gets their own `browser_id`.** Two users of one browser don't see each
  other's work (see
  [Show a browser its own work](../user-guide/users-computer-and-browser.md#show-a-browser-its-own-work)).
- **`user` never changes for a main view.** It is known once the main view is made. A session
  that was saved to disk gets the name and the email of the request that opens it again.
  Without `user_header`, and on Qt and Textual, it is None.

The server can't tell the proxy's requests from others. Anyone who reaches the server
another way can name any user in the header. So:

- **Only the proxy may reach the server.** Keep the server on its default address
  `127.0.0.1`, behind a proxy on the same machine, or on a network that only the proxy reaches.
- **The proxy sets the headers on each request.** It must replace a header of each name that the
  browser sent, the name's and the email's too. nginx's `proxy_set_header` does.

With the Basic Auth of [Deploy behind nginx](#deploy-behind-nginx), add this line to the
`location` block. nginx then sends the name that the user typed:

```nginx
        proxy_set_header Remote-User $remote_user;
```

For OIDC, such as Keycloak, Microsoft Entra ID or Google, put
[OAuth2 Proxy](https://oauth2-proxy.github.io/oauth2-proxy/) beside nginx. nginx asks OAuth2
Proxy whether each request is logged in (`auth_request`), and sends the user that it answers.
This recipe follows OAuth2 Proxy's guide for nginx, and has not been tried with ComposeUI yet.
Start OAuth2 Proxy with the client that the identity provider gave the app, with
`--reverse-proxy` and `--set-xauthrequest`, then add these blocks to the `server` block:

```nginx
    location /oauth2/ {
        proxy_pass http://127.0.0.1:4180;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Auth-Request-Redirect $request_uri;
    }

    location = /oauth2/auth {
        proxy_pass http://127.0.0.1:4180;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Content-Length "";
        proxy_pass_request_body off;
    }

    location @oauth2_signin {
        return 302 /oauth2/sign_in?rd=$scheme://$host$request_uri;
    }
```

In the app's `location /` block, add:

```nginx
        auth_request /oauth2/auth;
        error_page 401 = @oauth2_signin;
        auth_request_set $user $upstream_http_x_auth_request_user;
        auth_request_set $email $upstream_http_x_auth_request_email;
        proxy_set_header Remote-User $user;
        proxy_set_header Remote-Email $email;
```

Set `user_email_header="Remote-Email"` to read the email. OAuth2 Proxy gives no name for
display.

The user is the provider's id of the user. With `--prefer-email-to-user`, OAuth2 Proxy gives
the user's email instead. Its address `/oauth2/sign_out` logs the user out of OAuth2 Proxy,
not of the identity provider: set it in `logout_url` (see
[Log the user out](#log-the-user-out)).

## Log the user out

Set the login proxy's logout address in `logout_url`. The page then shows the user at the right
of its header: a menu, named by the user's name or else their id, with their email and a
**Log out** entry. Log out sends the page to the proxy's address, and the proxy logs the user
out:

```python
import composeui as cui


@cui.define_view
class GreetingView(cui.MainView):
    hello: cui.LabelView = cui.child(cui.LabelView, text="Hello")


if __name__ == "__main__":
    cui.run(
        GreetingView,
        web_settings=cui.WebSettings(
            user_header="Remote-User",
            user_email_header="Remote-Email",
            logout_url="/oauth2/sign_out",
        ),
    )
```

`logout_url` is a path of the server, such as `"/oauth2/sign_out"`, or an `http` or `https`
URL. It needs `user_header`. Log out works as follows:

- **The session stays.** Log out works as closing the tab does: when the same user logs in
  again before the session ends (`session_ttl`), they find the app as they left it. Another
  user who logs in gets a session of their own.
- **The app decides what Log out does.** Log out calls `MainView.on_log_out`, which calls
  `MainView.log_out`. Override `on_log_out` to ask first, or to end the session too. Call
  `log_out` when the user can leave. If it is never called, the user stays in the app.
- **The page leaves with the next answer.** After `log_out`, the session's next answer sends
  the page to `logout_url`: the answer of the click on Log out, of a dialog's answer, of the
  poll that brings a job's result, or of the page's load. Without `logout_url`, and on Qt and
  Textual, `log_out` does nothing.
- **One Log out at a time.** While a job that `on_log_out` started runs, another click on Log
  out does nothing. Once the app called `log_out`, a click on Log out leaves without calling
  `on_log_out` again. Else a second job's `log_out` would send the user back to the proxy once
  they log in again. Only the jobs that `on_log_out` starts count: start such a job there, not in
  a dialog's answer.

For example, this main view asks before Log out, and ends the session once the user agrees:

```python
import composeui as cui


@cui.define_view
class AppView(cui.MainView):
    confirm_log_out: cui.DialogView = cui.child(
        cui.DialogView, title="Log out?", text="Your work here ends.", kind=cui.DialogKind.CONFIRM
    )

    def on_log_out(self) -> None:
        self.confirm_log_out.ask(self.end_and_log_out)

    def end_and_log_out(self) -> None:
        self.close()  # ends the session, as Exit does
        self.log_out()
```

To warn about unsaved changes instead, call `self.ask_discard_changes(proceed=self.log_out)` in
`on_log_out` (see [Unsaved changes](../user-guide/saving-and-loading-state.md#unsaved-changes)).
This also asks about the run of a task built with `asks_before_close`. As `log_out` leaves the jobs
running, call `self.jobs.drop()` before it in `proceed`.
