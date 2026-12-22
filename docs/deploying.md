# Deploying

These pages are for the person who puts a web app where other people use it: on a network, or on a
server behind a reverse proxy. [The web backend](user-guide/web-backend.md) explains how the web
app works.

- [Serving the app to other users](deploying/serving-the-app.md): what the app does not do for
  you, how long sessions last, sessions kept on disk, what the server refuses, and its limits
- [Deploying behind a proxy](deploying/deploying-behind-a-proxy.md): HTTPS with nginx, the user
  that a login proxy names, and Log out

```{toctree}
:hidden:

deploying/serving-the-app
deploying/deploying-behind-a-proxy
```
