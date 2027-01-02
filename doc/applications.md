# MyNode Applications

MyNode applications live in `rootfs/standard/usr/share/mynode_apps/<short name>` in this repo. Each app folder holds an icon, a JSON file describing the app, install and service scripts, and optional web files. MyNode loads every app folder it finds there, so an app is shipped by adding its folder to this repo.

## Creating an Application

Run the create script from the repository root:

```
app_sdk/create.py
```

It asks for the application name, a short name, ports, and which services the app depends on, then writes the filled-out template to `rootfs/standard/usr/share/mynode_apps/<short name>`.

After the files are created, update the icon, install script, service file and screenshots, then check the app:

```
app_sdk/create.py check <short name>
```

The check looks for missing files, leftover `FILL_IN` placeholders, and an unpinned or stale download hash or Docker image digest.

## Pinning Downloads

Every download must be pinned to a hash, and the pin must be updated whenever `latest_version` changes. Installs fail if a download does not match its pin.

- **Source downloads:** the app is listed in `MARKETPLACE_APPS` in `scripts/print_app_download_hashes.sh`. Run `scripts/print_app_download_hashes.sh <short name>` and paste the printed value into `download_source_sha256` in the app's JSON file.
- **Docker images:** name the image in `docker.pull` (see Docker Launcher) and add it to `MARKETPLACE_DOCKER_IMAGES` in the same script. Run it, and paste the printed value into `IMAGE_DIGEST` under `install_env_vars` in the app's JSON. Keep the literal tag in the value, not `{VERSION}`. The install script does not pull anything.

## Testing on a Device

Push the app to a development device:

```
app_sdk/create.py push <short name> <device ip>
```

This checks the app, copies its folder to the device over SSH (as `admin`, or `--user`), and installs it. Run it again after each change. On the device it:

- replaces `/usr/share/mynode_apps/<short name>`, so deleted files are removed too
- runs `mynode-manage-apps init` and `mynode-manage-apps install <short name>`
- reloads nginx if the app has an nginx config, restarts the web UI so Python and template changes load, and restarts the app's service if it is running

`install` only reruns the install script when `latest_version` changed. Pass `--reinstall` to rerun it without a version change; this also resets the app's generated login password. Push fails if a source download's `download_source_sha256` or a Docker image pin does not match `latest_version`, since the device would refuse the download or install the old image.

The app then appears on the Marketplace page, where it can be enabled and uninstalled like any other app. An app the device did not already have also gets a "Remove from Device" button once uninstalled. The device should run a MyNode build from the same branch, since apps can rely on newer app settings.

Deploying the whole rootfs works too, and picks up changes outside the app folder. Build it with `make rootfs`, copy it to the device as described in the [development guide](development.md), then reload the apps without rebooting:

```
sudo mynode-local-upgrade ~/mynode_rootfs_<device type>.tar.gz apps
```

## Publishing an Application

After testing the app and verifying it works well, submit a Pull Request that includes the app folder and its entry in `scripts/print_app_download_hashes.sh`.

We reserve the right to reject any apps for any reason. We will review it as part of the pull request. Some rules:

- No altcoins
- Must have an applicable category
- Must pin all downloads and Docker images
- Must be a quality application

## Application Contents

Each application lives in its own folder under `rootfs/standard/usr/share/mynode_apps/<short name>`. The template app is named "sampleapp" and `create.py` renames every file to the short name of the app being created. Replace *sampleapp* below with your app's short name.

The folder holds plain files and folders only, and its name is the app's `short_name`.

**Apps that cannot be loaded.** MyNode checks each app before it loads it, with the same rules as `app_sdk/create.py check`, so that App Permissions matches what the app's settings give it. It does not check what the app's code and scripts do, so only add an app from someone you trust. An app that does not pass is turned off. Its tile says "Needs an update", its Marketplace page and the log of `mynode-manage-apps init` list the reasons, and it cannot be installed. Its data stays, and it can be enabled again after an update. The rules are in `application_package.py`:
- There are no links in its folder.
- `short_name` has lowercase letters, digits and underscores, and starts with a letter. An app with a name MyNode uses itself, such as `settings` or `mynode_...`, is skipped, with a line in the log only. So is an app that does not come with MyNode and has the name of a system account.
- Every setting holds the kind of value listed under Application Data: text, a number, true or false, or a list. Names and other short texts are one line, without control characters. Links start with `https://`, `http://` or `/`.
- `linux_user` is the app's own name, `bitcoin` or `root`.
- Each entry of `bitcoin_rpc_methods` is one method, and each entry of `lnd_permissions` is one permission.
- Its ports are numbers from 1 to 65535, without a zero in front.
- Its ports and `tor_service_name` are not MyNode's or another app's. When two apps want the same one, the app that comes with MyNode keeps it, then the one that is installed.
- Its service file has only what is listed under sampleapp.service below.

### sampleapp.png
This is the app icon. It should be updated to your app's icon. It must be a PNG file and should have a transparent background. If squarish, it should have rounded corners.

### sampleapp.json
This is the core file that controls your application information. It will require several updates. Details are specified in the Application Data section below.

### sampleapp.service
This is the systemd service file that will launch your application. Updating the "ExecStart" line is required. Uncomment the `wait_on_*.sh` lines for any services your app depends on. An app has one service, named after it, and MyNode installs its own copy of the lines, without the comments. A command-line tool has none.

- **`User=` and `Group=`** are the `linux_user` from the JSON file.
- **Lines that start with `+`** run as root and can only be MyNode's own steps, for this app: `wait_on_bitcoin.sh`, `wait_on_lnd.sh`, `mynode_app_credentials.sh prepare` (see Bitcoin and Lightning Access), `mynode_app_address.sh`, and `mynode-app-docker` for a Docker app (see Docker Launcher). Without Docker they go through `mynode_root_step.sh` (see Sandbox).
- **`Wants=` and `After=`** can have MyNode's services and the apps in `installed_app_dependencies`.
- **Variables** go on the `ExecStart` line, `ExecStart=/usr/bin/env PORT=17000 /usr/bin/node app.js`, not in `Environment=`. `EnvironmentFile=` can be the app's `bitcoin_rpc.env` or `/run/mynode/sampleapp.env`, both with a dash in front.
- **The other settings** it can have are `Description`, `WorkingDirectory`, `UMask` (0022, 0027 or 0077), `Type`, `KillMode`, `Restart`, `RestartSec`, `TimeoutSec`, `SuccessExitStatus` (143), `LimitNOFILE`, `StandardOutput` and `StandardError` (journal), `SyslogIdentifier`, the `Exec` lines with one command each and no quotes around the command itself, and `WantedBy=multi-user.target`. A line cannot go on in the next one.

An app that has to know the addresses it can be opened at runs `mynode_app_address.sh`, which writes them to `/run/mynode/sampleapp.env`: `APP_ADDRESSES` has all of them, separated by commas, and `APP_PUBLIC_ADDRESS` the Tor address, or the local IP when Tor remote access is off. Terminal is an example:
```
ExecStartPre=+/usr/bin/mynode_root_step.sh /usr/bin/mynode_app_address.sh wetty
EnvironmentFile=-/run/mynode/wetty.env
ExecStart=/usr/bin/env ALLOWEDORIGINS=${APP_ADDRESSES} /usr/bin/node build/main.js
```

These rules are not for an app whose `linux_user` is root, which App Permissions shows with full access. Its file is used as it is.

### screenshots/*.png
All PNG files within the screenshots folder will be copied to the proper MyNode folders to be displayed on the Marketplace page for the app.

### scripts/install_sampleapp.sh
This script is required. The script will be executed from within the application install directory. The install tarball will have already been downloaded, checked against `download_source_sha256`, and extracted, so files will be present in the current folder. Any steps to install the application must be performed in this script. It runs as the app's user, which cannot use Docker: MyNode gets the image of a Docker app once this script has run (see Docker Launcher).

### scripts/uninstall_sampleapp.sh
This script must be present, but content is optional. By default, during uninstall will remove the app installation folder. This script will be run prior to deletion in case any special steps need to be performed.

### scripts/pre_sampleapp.sh
This script is optional. If present, it will run prior to launching the application, as the app's `linux_user`.

### scripts/post_sampleapp.sh
This script is optional. If present, it will run after launching the application.

### The app page
Every app gets the standard app page at "/app/sampleapp/info", made from the JSON file: `app_page_content`, `app_page_additional_buttons`, `app_page_secret`, `data_manageable` and so on. An app has no page code of its own.

### Web pages
MyNode makes the nginx config of a web app from `nginx` in its JSON, so an app has no nginx file of its own. The template sets `"nginx": {}`, which fits most apps; see nginx Settings below for the others.

## Ports

A web app listens only on localhost, and nginx serves it on the app's public ports:

- The app listens on `127.0.0.1:<internal_port>`, which defaults to `http_port + 10000`. MyNode publishes the port of a Docker app there (see Docker Launcher). An app that starts Docker itself publishes on localhost only: `--publish 127.0.0.1:18000:<container port>`, never on all interfaces (`-p 8000:8000`).
- nginx listens on `http_port` (plain HTTP) and `https_port` (HTTPS) and proxies both to the localhost port. The `http_port` and `https_port` values in the JSON are these public ports, and tiles, Tor and the firewall all use them.
- A port in `extra_ports` that is not a web page, such as the one miners use for Public Pool or DATUM, is served by nginx too when a Docker app lists it in `tcp_ports` (see Docker Launcher): MyNode publishes the container on `127.0.0.1:<port + 10000>`, and nginx passes connections to the port on to it as they are. The app sees them come from the device, not from the visitor's address.
- The app's own scripts that call its API use the localhost port directly. Install env vars can use `{INTERNAL_PORT}`.
- On the device, only nginx, root, `admin` and the app's own `linux_user` can connect to the localhost port, and to the network of the app's containers. Other accounts are refused, those of other apps too. The rules are made from the app definitions, in `update_app_port_rules()` in `var/pynode/firewall_info.py`.
- An app that runs with an account of its own answers TCP connections on `internal_port` and `extra_ports` only. Its service can listen on another port, but connections to it time out, those from the device too. A helper process of the app can use a Unix socket instead. Its connections to others need a port that Linux picks, which is the default: one from a source port the app sets itself times out. That goes for apps in containers too.
- An app sends UDP to ports 53 (DNS), 123 (NTP) and 443 (HTTPS) only, from its account and from its container. Names on the local network, such as `mynode.local`, are answered by MyNode, and no program publishes one through avahi.
- An app cannot open MyNode's web UI, BTCPay Server, or the pages of apps with the MyNode login at their public ports, neither from its account nor from its container. Apps with `"login": false`, such as LNbits and Mempool, stay open to others.

Set `internal_port` in the app JSON only when the app does not use the default (for example when it has no `http_port`), or to `null` for an app that does not follow this. `app_sdk/create.py check <app>` checks that every port the app publishes is `127.0.0.1:<internal_port>`, that the `nginx` setting can be used, and that no other app uses any of its ports.

For example, with `http_port` 8000 and `https_port` 8001, the app listens on `127.0.0.1:18000`, and nginx serves 8000 and 8001, both proxied to 18000.

This keeps nginx the only listener on an app's public ports, so the firewall rules, TLS and shared nginx settings apply to every app the same way, and onion ports reach the app through nginx too.

Apps that follow this today:

| App | HTTP / HTTPS (nginx) | App on localhost |
|---|---|---|
| Alby Hub | 3040 / 3041 | 13040 |
| BTCPay Server | 49392 / 49393 | 61392 |
| Canary | 3005 / 3006 | 13005 |
| DATUM | 21000 / 21001, and 23334 for miners | 31000 and 33334 |
| Jam | 5020 / 5021 | 15020 |
| JoinMarket orderbook | 62601 / 62602 | 26601 |
| LndBoss | 8055 / 8056 | 18055 |
| LNbits | 5000 / 5001 | 15000 |
| LNDHub | 3000 / 3001 | 13000 |
| Mempool | 4080 / 4081 | 14080 |
| Netdata | 19999 / 20000 | 29999 |
| Nostr relay | 5050 / 5051 | 15050 |
| Public Pool | 3333 and 3334, not web pages | 13333 and 13334 |
| Sphinx Relay | 53001 / none | 63001 |

Before picking ports for a new app, check that neither the public ports nor the localhost port are in use (`grep -rn '<port>' rootfs/standard`).

### nginx Settings

With `"nginx": {}`, `http_port` and `https_port` both require the MyNode login and go to the app on `127.0.0.1:<internal_port>`. An app with only one of the two ports is served on that one. WebSockets work, uploads can be up to 32 MB (5 MB for an app without the login), and an answer can take up to 10 minutes (1 minute without the login). The app gets the address of the visitor in `X-Real-IP` and `X-Forwarded-For`, and the host name they used in `Host` and `X-Forwarded-Host`.

| Setting | Example | What it does |
|---|---|---|
| `root` | `"build"` | Serves the static files in this folder of the app's install folder, instead of an app on localhost. A path without a file gets the start page, and so does a link. |
| `login` | `false` | Opens the app without the MyNode login (see Apps without the MyNode login). |
| `paths` | `{"/api/": 3334}` | Sends the paths that start with this to another port. That is one of the app's own ports, from `extra_ports` or `internal_port`, or one in the `extra_ports` of an app listed in `installed_app_dependencies`. |
| `local_paths` | `["/NOTIFY"]` | Paths that programs on the device, such as Bitcoin's `blocknotify`, can open on `http_port` without the login. Other apps cannot (see Ports). Tor connects from the device too, so list only paths that are harmless for anyone with the app's onion address. |
| `closed_paths` | `["/info"]` | Paths that nobody can open through nginx, with everything below them, in upper or lower case. `"/"` closes only the start page. The app then gets every address as nginx reads it: with `..` and `//` worked out, and `%2F` as `/`. Addresses with a backslash are refused. |
| `links` | `false` | Links elsewhere, bookmarks and the way back from the login open the app at its start page only. Set it for an app that changes something on a `GET`, as LndBoss does with its payment pages. |
| `frames` | `true` | Pages elsewhere can show the app in a frame. Only for an app without the MyNode login that shows the same to everyone, such as Mempool. |

`websocket` was needed for WebSockets before. It does nothing now.

## MyNode Login

Apps that manage the node, such as wallets, Lightning tools, terminals and dashboards, require the MyNode web login on every port that serves them: the HTTP port, the HTTPS port and their onion addresses. nginx checks for a MyNode session before a request reaches the app. An app's own login, if it has one, comes after that.

Every app that sets `nginx` in its JSON has this. The app itself has nothing to do for it, except that:

- **Login page:** without a session, a request is redirected to `/mynode_ui/login` on the app's port. That leads to the web UI's login page on the same host (port 80 or 443), and returns to the requested page after logging in. Whoever can reach the app needs to reach the web UI at the same address too. On the app's own onion address, `/mynode_ui/login` is a login page itself, for the Tor access password shown on the Tor page. That password opens these apps on their onion addresses and nothing else. The Open buttons in MyNode do not ask for it: over Tor they lead to `/open-app/<port>` in the web UI, which adds a token for that app to the link. The page names the app from the `name` in its JSON, matched by `http_port` or `https_port`. Services that are not in the app list are named in `LOGIN_BUILTIN_APP_NAMES` in `mynode.py`.
- **Reserved paths:** nginx passes `/mynode_ui/login` and `/mynode_ui/static/` on the app's ports to the MyNode web UI. The app must not use any path under `/mynode_ui/`.
- **Cookies:** the app gets its own cookies but not the MyNode session cookie. Browsers send cookies to every port of a host, so give the app's cookies names of their own. These names reach only the app they belong to: `sessionid` (LNDg), `cookie_access_token` (LNbits), `Thub-Auth` (Thunderhub) and `.AspNetCore.Identity.Application` (BTCPay Server).
- **Requests from other pages:** a page of another app, or of any other site, can link to the app, which opens it in the whole window. Its forms, scripts, frames and WebSockets get `403`. Over plain HTTP browsers do not say where a simple `GET` comes from, so there an app must not change anything on a `GET`. If it does, set `links` to `false`. An app that sends `Referrer-Policy: no-referrer` cannot submit ordinary HTML forms on its HTTP port, as browsers then hide that the form is its own. `fetch()` is not affected, and neither is HTTPS.
- **Calls from the device:** the app's own scripts and services, and those that run as root, use its localhost port, which has no login (see Ports). If something can only call the public port, list that path in `local_paths`, as DATUM does for `/NOTIFY`.
- **Onion services made by the app:** if the app creates its own onion service, turn it off or point it at an nginx port. One pointed at the localhost port reaches the app without the login.

Apps that require the MyNode login: Alby Hub, Astral, BTC RPC Explorer, Canary, Caravan, CKBunker, DATUM, Glances, Jam, Lightning Terminal, LndBoss, LNDg, Netdata, Opendime (USB extras), RTL, Specter, Tailscale, Terminal (WeTTY) and Thunderhub.

### Turning off the MyNode login

In Settings, under MyNode Login for Apps, the owner can turn off the MyNode login for some apps that have a login of their own: Alby Hub, Lightning Terminal and RTL. The app then opens with only its own login on the local network. Over Tor and from the internet the MyNode login stays, and so do the host names, the refusal of requests from other pages, and Force HTTPS. It is on again when the app is installed again after an uninstall.

An app is offered there when it sets `login_optional_since` to the first version this is fine for. Devices that run an older version of the app are not offered it. Set it only when all of this is true:

- The app's login is not in a cookie. Browsers send cookies to every port of a host, so over HTTP other apps could be sent it. A token the page keeps in `sessionStorage` or `localStorage` and sends in a header is fine.
- Nothing that matters can be read or changed before the login, including WebSockets and setup pages.
- MyNode sets the app up with a generated password, and the app limits attempts or the password is too long to guess.

If the app limits attempts by address, it has to know the visitor's address. In a container, requests come from the address of the app's network, which `{NGINX_ADDRESS}` gives the app (see `env` in Docker Launcher).

### Apps without the MyNode login

An app that is meant to be used by other people or by other software sets `"login": false` in `nginx`, and keeps its own logins or accounts. App Permissions then says that it can be opened without the MyNode login. These are the apps that do, and the parts of MyNode that work the same way:

| App | Who uses it |
|---|---|
| BTCPay Server | Customers paying invoices and visiting stores. Store owners use BTCPay's own login. |
| LNbits | People given LNbits wallet links. The admin side uses LNbits' own super user login. |
| LNDHub | Wallet apps, each with its own LNDHub account. |
| Mempool | Anyone looking up blocks and transactions. It is read-only. |
| Public Pool UI | Miners checking their stats on the pool. |
| Nostr relay | Nostr clients. |
| JoinMarket orderbook | JoinMarket users reading the public orderbook. |
| Sphinx Relay | The Sphinx phone app, which uses its own token. |

These apps answer only to the host names the MyNode web interface accepts: IP addresses, `.onion` names, MyNode's built-in names such as `mynode.local`, and the names added in Settings under Allowed Host Names. Any other name gets `421`.

Someone who opens an app by their own domain name, for example a BTCPay store behind a port forward, adds that name under Allowed Host Names. Docker containers can reach these apps on the host as `host.docker.internal`. For apps that require the MyNode login, the login check already refuses names the web interface does not accept.

A link elsewhere opens these apps as usual. Anything else that a page elsewhere sends them, such as a form or a script's request, arrives without cookies, so an API for other pages needs a key or a token. Pages elsewhere cannot show them in a frame, unless the app sets `frames`. BTCPay Server decides that itself, for its checkout.

Services without a web interface, such as Electrum Server, Bitcoin RPC, LND's gRPC and REST APIs, and the Stratum ports of Public Pool and DATUM, are used by their own clients with their own credentials. nginx asks for no login there.

### The login and the firewall

The MyNode login decides whether a request to an app needs a MyNode session. The firewall decides which addresses can connect to the app's ports at all. Under Settings, Reachable From the Internet chooses the services that accept connections from any address, with defaults in `FIREWALL_DEFAULT_PUBLIC_SERVICES` in `var/pynode/firewall_info.py`. Every other service accepts connections from the local network only. The two are independent. For example, LNbits can be reachable from the internet without a MyNode login, while RTL is reachable from the local network and requires one.

The older public app tunnels in `var/pynode/public_apps.py` (Premium+, ports 6001 to 6003) are a separate feature and are unrelated to both.

## Bitcoin and Lightning Access

An app made from the template runs as its own `linux_user`, outside the bitcoin group (`"linux_user_in_bitcoin_group": false`), and does not use the node's own Bitcoin RPC login or LND's admin macaroon. Instead its JSON lists what it calls, and MyNode makes credentials for just that:

- `bitcoin_rpc_methods`: a Bitcoin RPC login limited to these methods, for example `["getblockchaininfo", "getblock"]`. The RPC user is the app's short name, and the RPC port is 8332. The list limits which methods the login can call, not their arguments: a wallet method works on every loaded wallet. A few apps that ship with MyNode (LND and Specter) have `["*"]`, a login that can call every method. MyNode does not accept that from any other app, and `app_sdk/create.py check` reports it.
- `lnd_permissions`: an LND macaroon limited to these permissions. Use `uri:` permissions for the calls the app makes, for example `"uri:/lnrpc.Lightning/GetInfo"`, or `entity:action` permissions such as `"offchain:read"` for a tool that manages the whole node. `lncli listpermissions` on a device lists both kinds. LND's TLS certificate is `/mnt/hdd/mynode/lnd/tls.cert`. This is the only way for an app to use LND: LND, Loop, Pool and Lightning Terminal run as their own user, `lnd`, and neither the `bitcoin` user nor the bitcoin group can read their other files.
- `loop_macaroon`: `true` gives the app a copy of Loop's macaroon, for a tool that controls Loop. It can do everything Loop can.

The credentials are in `$APP_CREDENTIALS_DIR/<short_name>/` (`/var/lib/mynode/app_credentials`, set in `/usr/share/mynode/mynode_config.sh`), and only `linux_user` can read them:

| File | Contents |
|---|---|
| `bitcoin_rpc_password` | The app's RPC password, on one line. It stays the same while the app is installed. After an uninstall, the next start of Bitcoin replaces it. |
| `bitcoin_rpc.env` | The same login as environment variables: `BTC_RPC_USER`, `BTC_RPC_PASSWORD`, `BTC_RPC_HOST`, `BTC_RPC_PORT` and `BTC_RPC_PROTOCOL`. A service can load it with `EnvironmentFile=-/var/lib/mynode/app_credentials/<short_name>/bitcoin_rpc.env`. Keep the dash: the file is not there before the credentials step of the first start, and systemd reads it again for each later step. This file is root's, so the app gets the variables from its service and reads the password file when it needs the login another way. |
| `lnd.macaroon` | The app's macaroon, baked again every time the app starts. Baking a new one revokes the one before, and uninstalling the app revokes it. |
| `loop.macaroon` | A copy of Loop's macaroon, made every time the app starts. It is not there if Loop has not run yet. |

Bitcoin only reads logins when it starts, so each time it starts MyNode makes a login for every app that lists methods, installed or not. An app that is copied to a running device has no login until Bitcoin restarts: its service does not start, and its log says why. When an app's list changes, the login keeps the old list until Bitcoin restarts. An upgrade of MyNode restarts the device, so neither needs a step from the user. While developing, restart the device, not Bitcoin alone: a service that still logs in to Bitcoin with its cookie reads it only once, and Bitcoin makes a new cookie each time it starts.

The service makes the credentials with one root step, after waiting on LND when the app has a macaroon. The wait scripts use the node's own credentials, so they run as root too. A Docker app, which is not in the sandbox, leaves out `mynode_root_step.sh` (see Sandbox):

```
ExecStartPre=+/usr/bin/mynode_root_step.sh /usr/bin/wait_on_bitcoin.sh
ExecStartPre=+/usr/bin/mynode_root_step.sh /usr/bin/wait_on_lnd.sh
ExecStartPre=+/usr/bin/mynode_root_step.sh /usr/bin/mynode_app_credentials.sh prepare sampleapp
ExecStartPre=/bin/bash -c 'if [ -f /usr/bin/service_scripts/pre_sampleapp.sh ]; then /bin/bash /usr/bin/service_scripts/pre_sampleapp.sh; fi'
```

The pre script, or the app itself, then reads them as the app's user:

```bash
source /usr/share/mynode/mynode_config.sh
RPC_PASSWORD=$(head -n 1 $APP_CREDENTIALS_DIR/sampleapp/bitcoin_rpc_password)
MACAROON_FILE=$APP_CREDENTIALS_DIR/sampleapp/lnd.macaroon
```

Read the password every time the app starts, not in the install script: the app's user cannot read it before the first start, and it can change while the app is not installed.

A Docker app mounts the files instead, for example `--mount type=bind,src=/var/lib/mynode/app_credentials/sampleapp/lnd.macaroon,target=/lnd/app.macaroon,readonly`.

List the exact calls from the app's source for the version in `latest_version`. A call that is left out fails only when the app makes it (Bitcoin answers 403 Forbidden for a method that is not in the list), so test every feature, and update the lists when the app's version changes. `app_sdk/create.py check <app>` checks the lists' format and the service lines above.

## Service Restrictions

MyNode keeps one file of systemd settings for the services of apps that do not use Docker, `/usr/share/mynode/mynode_service_restrictions.conf`. When apps are loaded (`mynode-manage-apps init`, which runs at startup and on every upgrade), each service that qualifies gets a link to that file, `/etc/systemd/system/<service>.service.d/mynode_restrictions.conf`, and the link is removed from every service that does not. A service qualifies when it runs as a user other than root and its app either does not set `requires_docker_image_installation` or leaves its container to MyNode with `docker` (see Docker Launcher), so the service file does not start Docker itself. The settings today:

- `InaccessiblePaths=-/run/docker.sock`: the service has no Docker access.
- `NoNewPrivileges=yes`: setuid and setgid programs such as `sudo` run without their extra rights.
- `SystemCallFilter=~@debug`: no `ptrace` or other debugging calls.

Lines that start with `+` (`ExecStartPre=+`, and the `ExecStart=+` of the Docker launcher) run as root and are not restricted by these three settings. `systemctl cat <service>` shows a service file together with these settings. An app that needs Docker must set `requires_docker_image_installation`; `app_sdk/create.py check <app>` reports a service that starts Docker without it. The service file of an app can only have the lines listed under sampleapp.service in Application Contents.

## Sandbox

An app that does not use Docker runs with only its own files, without a setting for it: `mynode-manage-apps init` links a second file of systemd settings, `/usr/share/mynode/mynode_app_sandbox.conf`, into the drop-in folder of its service. The app needs its own `linux_user` with `"linux_user_in_bitcoin_group": false`, and one service named after the app. `app_sdk/create.py check <app>` reports what does not fit. An app that shares the `bitcoin` account or its group is left out on a device, and fails the check.

An app that cannot work in the sandbox sets `"sandbox": false`. It also sets `"access_type": "exception"` and gives the reason in `access_note`, which App Permissions shows with full system access. Tailscale is the only one. Without that `access_type`, a device leaves the app in the sandbox. A change to `sandbox` is used when the app is next started after apps are loaded.

What the app's service can use:

| Area | In the sandbox |
|---|---|
| `/mnt/hdd/mynode/<short_name>`, `/opt/mynode/<short_name>` and a `/tmp` of its own | Read and write |
| `/var/lib/mynode/app_credentials/<short_name>` and the testnet setting (`$IS_TESTNET_ENABLED_FILE`) | Read |
| The rest of `/mnt/hdd`, `/opt/mynode` and `/var/lib/mynode` | Not there. A folder above something the app can use, such as `/mnt/hdd/mynode/settings`, looks empty except for that |
| `/home` and `/root`, the app user's own home folder included | No access. An app installed in the home folder of its own account can list that folder in `read_paths`, and LND and its apps can list the `lnd` user's folders in `/home/bitcoin` |
| The rest of the system, such as `/usr`, `/etc` and `/run` | Read, where the file permissions allow it |
| The system bus (`/run/dbus`) | Not there, so `systemctl` and the like do not work for the app |
| USB devices (`/dev/bus/usb`) and USB serial ports (`/dev/ttyACM*`, `/dev/ttyUSB*`) | Only with `"linux_user_groups": ["plugdev"]`, where the rules in `/etc/udev/rules.d` allow it. Also the ones plugged in later. Such an app sees the names in the device's `/dev`, but of the devices there it can open only these: `/dev/hidraw*` is refused, so an app uses libusb for a HID device. In a container, see Docker Launcher |
| Other hardware devices, root privileges and system administration calls | None |
| The network | As without the sandbox |
| Programs outside the sandbox, those of the app's own account too | Out of reach. Accounts other than root and the app's own show as `nobody`, while group permissions work as usual |

An app that needs more of the data drive lists it. The paths must be plain paths in `/mnt/hdd/mynode/`, and the file permissions still apply:

```
"sandbox": {
    "read_paths": ["/mnt/hdd/mynode/settings/.myapp_setting"],
    "write_paths": ["/mnt/hdd/mynode/myapp_backup"]
}
```

An app can have 512 processes and threads. One that needs more, such as a server with a thread for each client, sets the number in `sandbox` as `"tasks_max": 4096`, up to 65536.

A path that does not exist when the app starts is left out without an error, so an app that ignores one of its settings may be missing an entry here. A single file that is replaced while the app runs keeps its old contents for the app until the app restarts. An app that uses LND lists `/mnt/hdd/mynode/lnd/tls.cert` in `read_paths`; `create.py` adds it.

The `+` lines of the service run as root, but they get the same view of the files as the app. MyNode's own steps need the device's view, so in a sandboxed app they go through `mynode_root_step.sh`:

```
ExecStartPre=+/usr/bin/mynode_root_step.sh /usr/bin/wait_on_bitcoin.sh
ExecStartPre=+/usr/bin/mynode_root_step.sh /usr/bin/mynode_app_credentials.sh prepare sampleapp
```

The install and uninstall scripts run outside the sandbox, but programs such as `sudo` and `su` do not work in them either. What they leave running as the app's own user, or in its crontab, is ended when they are done. On Debian 10, systemd does not know a few of the settings and skips them; the file settings all work there.

The built-in apps in `application_info.json` are not in the sandbox by default. One joins by setting `sandbox` there, with the same rules. Electrum Server, JoinMarket, LND, Loop, Pool and Lightning Terminal do.

LND and Lightning Terminal can use a config of the owner's own, which can name any file. When one names a file that is not in the sandbox, LND, its channel backup, Loop, Pool and Lightning Terminal all run without it on that device, and the log of `mynode-manage-apps init` lists the file. This is looked at when the device starts.

To see whether the sandbox causes a problem on a device, turn it off for one app with a drop-in that is loaded after it, then undo it by deleting the file:

```
/etc/systemd/system/myapp.service.d/zz_no_sandbox.conf

[Service]
ProtectSystem=no
ReadOnlyPaths=
ProtectHome=no
PrivateDevices=no
DevicePolicy=auto
DeviceAllow=
TemporaryFileSystem=
BindPaths=
BindReadOnlyPaths=
SystemCallFilter=
```

Run `systemctl daemon-reload` and restart the app after either step.

## Docker Launcher

An app that runs in Docker describes its container in the `docker` setting, and MyNode starts it (for more than one, see Several containers below). The service file starts and stops it with:

```
User=myapp
ExecStart=+/usr/bin/mynode-app-docker run myapp
ExecStop=+/usr/bin/mynode-app-docker stop myapp
```

The `+` runs those two lines as root. The container itself runs as the app's `linux_user`, which must be the app's own user. `mynode-app-docker print myapp` prints the arguments it would pass to Docker and starts nothing.

```
"docker": {
    "pull": "myorg/myapp:{VERSION}",
    "container_port": 8080,
    "data_path": "/data",
    "credentials_path": "/credentials",
    "platform_files": { "lnd_tls_cert": "/lnd/tls.cert" },
    "host_access": true,
    "env": { "LND_ADDRESS": "host.docker.internal:10009" }
}
```

| <sub>Setting | <sub>Default | <sub>Description |
| --- | --- | --- |
| <sub>`pull` | <sub>none | <sub>The image to download when the app is installed, as `repository:tag`, where `{VERSION}` in the tag is the app's version. It is pulled by the digest in `IMAGE_DIGEST` under `install_env_vars` (see Pinning Downloads). A version the user picked on the Manage Apps page has no digest and is pulled by its tag. |
| <sub>`build` | <sub>false | <sub>Builds the image from the app's install folder, with the `Dockerfile` of the downloaded source or one the install script writes (those of Jam, LNbits, Mempool, Netdata and PyBlock start `FROM` the image pinned in `install_env_vars`), when the app is installed. Use either `pull` or `build`. |
| <sub>`device_runtime` | <sub>false | <sub>Instead of `pull` or `build`: runs the files the install script put in the install folder, with the device's own programs and libraries (see The device's own runtime below). Needs `command`. |
| <sub>`container_port` | <sub>none | <sub>The port the app listens on inside the container. It is published on `127.0.0.1:<internal_port>` (see Ports). |
| <sub>`tcp_ports` | <sub>{} | <sub>Ports from `extra_ports` that are not web pages, as port: port in the container, such as `{"3333": 3333}`. nginx passes them on to the container (see Ports), so the firewall settings apply to them. Never publish a port on all interfaces: Docker opens it past the firewall. |
| <sub>`data_path` | <sub>none | <sub>Where the app's data folder, `/mnt/hdd/mynode/<app>`, appears in the container. Not in `/dev`. |
| <sub>`data_folder` | <sub>none | <sub>A folder inside the app's data folder, such as `mysql/data`, to give the container as `data_path` instead of the whole folder. It must exist, so the pre-start script makes it. |
| <sub>`credentials_path` | <sub>none | <sub>Where the app's credentials folder appears in the container, read-only (see Bitcoin and Lightning Access). The files keep their names, for example `<credentials_path>/lnd.macaroon`. |
| <sub>`platform_files` | <sub>{} | <sub>Files of MyNode itself the container gets read-only, as name: path in the container. Today: `bitcoin_cli` and `lnd_tls_cert`. |
| <sub>`host_access` | <sub>false | <sub>Adds the name `host.docker.internal` for the device, so the app can reach Bitcoin, Lightning or Electrum Server. |
| <sub>`host_monitor` | <sub>false | <sub>Shows the app the device's statistics and running programs: `/proc`, `/sys`, `/etc/passwd` and `/etc/group`, read-only under `/host`. For an app that monitors the device, such as Netdata. App Permissions lists it. |
| <sub>`tor_proxy` | <sub>false | <sub>Gives the container the device's Tor proxy at `127.0.0.1:9050`, the address it also has outside. It is there a moment after the app starts. App Permissions lists it. Not with `terminal`. Specter is an example. |
| <sub>`env` | <sub>{} | <sub>Environment variables for the container. `{NGINX_ADDRESS}` in a value becomes the address that nginx's requests come from in the container, for an app that has to be told which proxy to trust. |
| <sub>`env_file` | <sub>none | <sub>A file in the app's data folder with more variables, one `NAME=value` per line, that the pre-start script writes. For passwords: values in `env` can be seen by every user of the device while the container runs. |
| <sub>`command` | <sub>[] | <sub>Arguments for the image's entry point. |
| <sub>`tmpfs` | <sub>["/tmp"] | <sub>Paths in the container that are a temporary file system, owned by the app's user. Not in `/dev`. |
| <sub>`memory` | <sub>1g | <sub>The container's memory limit, such as `512m`. Docker leaves it out, with a warning, on a device whose kernel has the memory cgroup turned off, which is the Raspberry Pi default. |
| <sub>`pids_limit` | <sub>512 | <sub>The most processes and threads the container may have. |
| <sub>`stop_timeout` | <sub>10 | <sub>Seconds the container gets to finish when it is stopped, up to 300. The service's `TimeoutSec` must be longer. |
| <sub>`writable_root` | <sub>false | <sub>Lets the container write to its own file system. Without it, only `data_path` and `tmpfs` are writable. |
| <sub>`setup` | <sub>false | <sub>For an app that must be set up before its port is published (see below). Needs `container_port`. |
| <sub>`terminal` | <sub>false | <sub>For an app people use in the Linux terminal (see below). Not with `container_port`. |

MyNode gets the image when the app is installed, never at start, and gives it the container's name: the app's short name.

Every container started this way runs as the app's user with no capabilities and no new privileges, on a Docker network of its own (`mynode_<app>`). The data folder, the credentials folder, the listed `platform_files` and the `host_monitor` paths are the only paths of the device it gets, apart from USB hardware wallets (below). An app that needs more has to start Docker itself, as root (see Apps that start Docker themselves). The network's bridge on the device is named `mn-<app>` when that fits in 15 characters, so a firewall rule can let one app reach a port of the device that the others cannot (Jam and the JoinMarket API, RTL and Loop, in `mynode_firewall.sh`).

**The device's own runtime.** An app that is installed on the device without Docker, such as a Node or Python app, can still run in a container, without an image of its own. With `device_runtime`, MyNode starts the app in an image that is empty and the same for every app, and gives it, read-only, the app's install folder at its own path, the device's `/usr` and the few files in `/etc` that programs need. BTC RPC Explorer is an example:

```
"docker": {
    "device_runtime": true,
    "command": ["/usr/bin/node", "./bin/www"],
    "container_port": 3002,
    "data_path": "/data",
    "host_access": true
}
```

The command starts in the install folder. The app differs in three ways from one that runs without a container:

- It listens on `0.0.0.0:<container_port>`, not on `127.0.0.1:<internal_port>`, where MyNode publishes that port.
- `127.0.0.1` is the container itself. The app reaches Bitcoin, LND's gRPC and REST APIs and Electrum Server at `host.docker.internal`, with `host_access`.
- It cannot write to its install folder. Files it makes go in `data_path`. The pre-start script can still write settings into the install folder, as it runs outside the container.
- The pre-start script finds in the data folder whatever the container left there, links included. It makes a new file for what it saves there (`rm -f` first, then write), and does not run anything from that folder.

`data_path` and `credentials_path` can be the paths the folders have on the device, as in RTL. The links and paths in the settings of an app that ran without a container then stay valid. An app that insists on writing to a folder in its install folder can have a link to the data folder there, as Public Pool does for its database.

Its service has `SuccessExitStatus=143`, the code most programs end with when they are stopped, so that a stopped app is not listed as failed. Leave `requires_docker_image_installation` out: the install script does not change, and there is no image to get.

**USB hardware wallets.** With `"linux_user_groups": ["plugdev"]`, the container of an app gets the USB devices and USB serial ports (`/dev/bus/usb`, `/dev/ttyACM*`, `/dev/ttyUSB*`) that the rules in `/etc/udev/rules.d` give to this group, and no others. A wallet that is plugged in later shows up in the container too, and libraries that wait for that, such as libusb, notice it. This is for an app with one container, whose image has no volume in `/dev`. Specter and CKBunker are examples.

**Several containers.** An app that needs more than one lists them in `containers`, each with a `name` and the settings above, and has nothing else in `docker`:

```
"docker": {
    "containers": [
        { "name": "db", "pull": "mariadb:10.9.3", "data_path": "/var/lib/mysql", "data_folder": "mysql/data" },
        { "name": "web", "build": true, "container_port": 8080, "env": { "DATABASE_HOST": "db" } }
    ]
}
```

On the device they are named `<app>-<name>`, and so are their images. They share the app's network and reach each other by `name`. They start in the order they are listed, each once the one before it runs (which does not mean it is ready to answer), and stop in reverse. When one ends, the others are stopped and the service starts all of them again. Only one can have `container_port`, `setup` is not available, and the data folder of one cannot be inside another's. The digest of an image from `pull` goes in `<NAME>_IMAGE_DIGEST`, such as `DB_IMAGE_DIGEST`, and `build` uses the folder with the container's name in the install folder. Mempool and Canary are examples.

**Apps that start Docker themselves.** Only root and `admin` can use Docker. An app that sets `requires_docker_image_installation` without `docker` needs `"linux_user": "root"`, and App Permissions shows it with full access. MyNode does not run one with any other user: it turns the app off when it loads the apps, and shows "Needs an update" (see Application Contents).

**Setup before the port is published.** An app whose first start must be finished by MyNode, such as Alby Hub, which MyNode sets up with a generated password, sets `setup`. Until the app has a saved password (`.app_password` in its data folder, see `save_app_default_password`), MyNode first starts a copy of the container named `<app>-setup` that publishes no port, and writes its address, `http://<ip>:<container_port>` on the app's network, to `/run/mynode/<app>_setup_address`. The app's pre-start script reads that file and sets the app up, then the copy is stopped and the app starts as usual. An app that needs a file in place before the copy starts, such as LNbits and its `.env`, writes it in a step above `setup`. The service file has three more lines around the pre-start script:

```
ExecStartPre=+/usr/bin/mynode-app-docker setup myapp
ExecStartPre=/bin/bash -c 'if [ -f /usr/bin/service_scripts/pre_myapp.sh ]; then /bin/bash /usr/bin/service_scripts/pre_myapp.sh; fi'
ExecStartPre=+/usr/bin/mynode-app-docker setup-stop myapp
ExecStart=+/usr/bin/mynode-app-docker run myapp
ExecStop=+/usr/bin/mynode-app-docker stop myapp
ExecStopPost=+/usr/bin/mynode-app-docker setup-stop myapp
```

The app's user cannot use Docker, so its scripts (install, uninstall, pre and post) cannot run Docker, directly or through `pull_app_docker_image` and `remove_docker_images_by_name`: MyNode pulls or builds the image once the install script has run, so the script can prepare the folder a build uses, and removes it after the uninstall script. Values for the container go in `env`, not in the service file. Its `EnvironmentFile=` can only be `/run/mynode/<app>.env`, the app's addresses, for the pre-start script, which passes the address on in `env_file` (Sphinx Relay is an example).

**Apps used in a terminal.** An app people use in the Linux terminal, such as PyBlock or Balance of Satoshis, sets `terminal`. It has no service file. MyNode gives it a command with its short name, `/usr/local/bin/<short_name>`, which `admin` runs without a password:

```
"docker": {
    "device_runtime": true,
    "terminal": true,
    "command": ["/opt/mynode/myapp/bin/myapp"],
    "data_path": "/mnt/hdd/mynode/myapp",
    "env": {"HOME": "/mnt/hdd/mynode/myapp"}
}
```

- What is typed after the command goes to the end of `command`. The app cannot open files in the home folder of the person running it. Its own settings go in `data_path`.
- Each start has a container of its own, so the app can run more than once at the same time. Closing the terminal ends it.
- The command works in scripts, in `cron` and with its output sent elsewhere. What is piped in only reaches the app when one of the arguments is `-`.
- MyNode makes the logins of `bitcoin_rpc_methods` and `lnd_permissions` when the app is started for the first time after a restart of the device. An app that needs them written to its settings can do that in a script that `command` names, which runs inside the container, as `start_lntop.sh` does.

The install script puts the program in the install folder. For example, npm installs into it with `npm install -g --prefix "$(pwd)" <package>@$VERSION`, and Go with `GOBIN="$(pwd)/bin"`. `HOME` is the install folder during the install, so remove the caches these tools leave there.

`app_sdk/create.py check <app>` checks the setting and the service lines. For an app with a compose file it prints notes on each service (its user, capabilities, mounts and published ports) as warnings; this needs PyYAML.

## Versions for Older Devices

An app installs `latest_version` on every device. If some devices need another version, list it in `version_overrides`. The first entry that matches the device is used:

```json
"latest_version": "v2.1.0",
"download_source_sha256": "v2.1.0 <sha256>",
"version_overrides": [
    { "maximum_debian_version": 10, "latest_version": "v1.4.0", "download_source_sha256": "v1.4.0 <sha256>" },
    { "archs": ["armv7l"], "latest_version": "v1.4.0", "download_source_sha256": "v1.4.0 <sha256>" }
]
```

- An entry needs `maximum_debian_version`, `archs` (names as in `supported_archs`), or both. With both, the device must match both.
- It can replace `latest_version`, `download_source_url`, `download_source_sha256`, `download_binary_url` and `install_env_vars`. Everything else stays the same.
- Each version has its own hash. `scripts/print_app_download_hashes.sh` prints one per version.
- A version the user picked on the Manage Apps page is used instead of either.

## Application Data

All application data is managed via a JSON file stored in the main application folder. A variety of settings allow control of the application, its dependencies, and how it appears within MyNode. Below is a table of the available settings and a description. Defaults for settings that are left out are set in `rootfs/standard/var/pynode/application_info.py`. A setting that is not in the table is left out.

After changing which settings MyNode reads, run `app_sdk/create.py check_doc` to confirm the table below still matches `application_info.py`.

| Setting                    | Type / Default         | Description                                                               |
| -------------------------- | ---------------------- | ------------------------------------------------------------------------- |
| <sub>name                               | <sub>Sample App | <sub>This is the display name of the application. Shown on the Marketplace and Manage Apps pages. |
| <sub>short_name                         | <sub>sampleapp | <sub>This is the "name id" of the app. It identifies the app, its files and its folders. It must match the app folder name. |
| <sub>author                             | <sub>Dictionary | <sub>This defines the "Author" item on the app's Marketplace page. It must contain a "name" and an optional "link" field with the address of a website. |
| <sub>website                            | <sub>Dictionary | <sub>This defines the "Website" item on the app's Marketplace page. It must contain a "name" and an optional "link" field with the address of a website. |
| <sub>category                           | <sub>lightning_app | <sub>This defines the section the app appears within the Marketplace. Options are bitcoin_app, lightning_app, communication, networking, device_management, and uncategorized. |
| <sub>short_description                  | <sub>Sample Data | <sub>This defines the short description of the app on an app tile before it is enabled. Ideally, it should be less than 20 characters. |
| <sub>description                        | <sub>Sample Data | <sub>This is the long description of an application that is displayed on the app's Marketplace page. It can be a single string or a list of strings to be displayed as paragraphs. |
| <sub>linux_user                         | <sub>sampleapp | <sub>The Linux user the app is installed and run as. It is created if needed, with a user ID that MyNode makes from its name, so there is no setting for it. It cannot use Docker, unless it is root (see Docker Launcher). It can be the app's own name, bitcoin or root, and must match User= in the service file. Everything in the app's data folder belongs to it: a folder with another owner, such as one from another device, is handed to it when the device starts. No other account can open the folder. Folders of apps that run as root are left as they are. Defaults to bitcoin if not set. |
| <sub>linux_user_in_bitcoin_group        | <sub>true | <sub>Whether linux_user is added to the bitcoin group, which can read Bitcoin's files but not LND's. The template sets false, and the app lists what it uses in bitcoin_rpc_methods and lnd_permissions instead (see Bitcoin and Lightning Access). When an installed app changes this to false, its install and data folders are handed from the bitcoin user to linux_user the next time apps are loaded. |
| <sub>linux_user_groups                  | <sub>[] | <sub>Other groups for the app's own user: "plugdev" to reach USB hardware wallets, also from a container, "debian-tor" to use Tor's control port. No other group can be used. A group left out is taken away again. |
| <sub>bitcoin_rpc_methods                | <sub>[] | <sub>The Bitcoin RPC methods of the login MyNode makes for the app, such as "getblockchaininfo" (see Bitcoin and Lightning Access). Empty means no login. ["*"] is every method, which MyNode accepts from LND and Specter only. |
| <sub>lnd_permissions                    | <sub>[] | <sub>The LND permissions of the macaroon MyNode makes for the app, such as "uri:/lnrpc.Lightning/GetInfo" (see Bitcoin and Lightning Access). Empty means no macaroon. |
| <sub>loop_macaroon                      | <sub>false | <sub>Gives the app a copy of Loop's macaroon (see Bitcoin and Lightning Access). |
| <sub>access_note                        | <sub>"" | <sub>One sentence shown under App Permissions on the app's page and when it is installed, for access the other settings do not describe. |
| <sub>access_type                        | <sub>"" | <sub>How App Permissions shows an app the other settings do not describe. "exception": an app that needs full system access, with the reason in access_note. "removed": an app that no longer runs and can only be uninstalled; its tile says "No longer available". Empty works it out from the settings above. |
| <sub>access_uses                        | <sub>[] | <sub>For an app with "access_type" "exception": the areas it uses, "Lightning" and "Bitcoin". Each gets a row under App Permissions. The app also always gets a Device row that says it has full system access. |
| <sub>access_from                        | <sub>"" | <sub>Built-in apps only: the short name of the app entry whose services are this app's, for App Permissions to show that entry's account and permissions. |
| <sub>access_account                     | <sub>"" | <sub>Built-in apps only: the account the app's services or containers run as, when it is not linux_user. App Permissions reads it. The app's LND macaroon then belongs to root, and the app's start script passes it on; other parts of MyNode keep using linux_user. |
| <sub>services                           | <sub>[short_name] | <sub>Built-in apps only: the app's systemd services, for an app with more than one or with one not named after the app. Each one gets the Service Restrictions when it qualifies. |
| <sub>latest_version                     | <sub>v0.0.1 | <sub>The version of the app to install. Replaces {VERSION} in download URLs. |
| <sub>version_overrides                  | <sub>[] | <sub>Other versions for devices that can't run latest_version (see Versions for Older Devices). |
| <sub>previous_install_folder            | <sub>null | <sub>For apps that used to be built into MyNode: the name their folder in /opt/mynode had, if it was not the short name. It is renamed when the app is loaded. Only for apps that come with MyNode. |
| <sub>minimum_debian_version             | <sub>10 | <sub>The minimum Debian version required to install the app. |
| <sub>supported_archs                    | <sub>null | <sub>This determines which device architectures are supported. Default is null which means all architectures are supported. Otherwise, this is a list of supported architectures, like ["aarch64","x86_64"]. |
| <sub>installed_app_dependencies         | <sub>[] | <sub>A list of app short names that must be installed before this app can be installed. |
| <sub>download_skip                      | <sub>false | <sub>This defines whether or not a download is required to install the app. Docker apps that name their image in `docker.pull` set this to true. |
| <sub>download_type                      | <sub>"source" | <sub>This defines the type of content being downloaded. It can be "source" or "binary". |
| <sub>download_source_url                | <sub>Sample Data | <sub>This is the URL to download the application and is typically a link to the GitHub source tar.gz file for a tag or release. It will be extracted and installed prior to running the apps install script. |
| <sub>download_source_sha256             | <sub>"v0.0.1 FILL_IN_SHA256" | <sub>The pinned "&lt;version&gt; &lt;sha256&gt;" of the source download. Installs fail if the download does not match. Generate it with scripts/print_app_download_hashes.sh in the MyNode repo and update it with every version change. |
| <sub>download_binary_url                | <sub>Dictionary | <sub>This is a dictionary of architectures to URL to download the application and is typically a link to the GitHub binary tar.gz file for a tag or release. It will be extracted and installed prior to running the apps install script. |
| <sub>install_env_vars                   | <sub>Dictionary | <sub>If any additional data is needed during the install process. This dictionary of key/value pairs will be available as env variables. Values can use {VERSION}, {SHORT_NAME}, {HTTP_PORT}, {HTTPS_PORT} and {INTERNAL_PORT}. |
| <sub>supports_app_page                  | <sub>true | <sub>Not currently used by MyNode. |
| <sub>supports_testnet                   | <sub>false | <sub>Indicates if the app supports Bitcoin testnet. If not, the app will be disabled when in testnet mode. |
| <sub>http_port                          | <sub>8000 | <sub>Indicates the HTTP port to be used by the application. This should be set for all web apps. The port will be automatically opened. nginx serves this port; the app itself listens on localhost (see Ports). |
| <sub>https_port                         | <sub>8001 | <sub>Indicates the HTTPS port to be used by the application. Typically, the HTTP port plus one. Served by nginx (see Ports). |
| <sub>internal_port                      | <sub>http_port + 10000 | <sub>The port the app listens on at 127.0.0.1, behind nginx (see Ports). Defaults to the HTTP port plus 10000; set it when the app has no http_port, or to null if the app does not follow this. |
| <sub>nginx                              | <sub>{} | <sub>Needed by every app with an http_port or https_port. MyNode makes the app's nginx config from it: both ports require the MyNode login and go to the app on internal_port. Settings: "root", "login", "paths", "local_paths" and "closed_paths" (see nginx Settings). Leave it out for an app without a web page. |
| <sub>extra_ports                        | <sub>[] | <sub>A list of additional ports to open in the firewall and on the app's onion address. The onion address serves http_port and https_port as 80 and 443; list them here too if something uses them there by their own numbers. |
| <sub>tor_service_name                  | <sub>myapp | <sub>The name of the app's Tor hidden service folder under /var/lib/tor, without the "mynode_" prefix. Only needed when it differs from the app's short name. |
| <sub>requires_bitcoin                   | <sub>true | <sub>This indicates a dependency on Bitcoin. If true, Bitcoin must be running before the application will start. This should be true for most apps. Some device management apps may set this to false. |
| <sub>requires_docker_image_installation | <sub>false | <sub>This indicates a dependency on Docker. If true, the app runs in Docker. Needs `docker` as well, unless `linux_user` is root. |
| <sub>docker                             | <sub>null | <sub>How MyNode starts the app's container (see Docker Launcher). |
| <sub>sandbox                            | <sub>null | <sub>What the app needs besides its own files: "read_paths" and "write_paths" list files and folders of the data drive, and "tasks_max" allows more than 512 processes and threads (see Sandbox). An app that does not use Docker runs in the sandbox without setting this. false runs it without, and needs access_type "exception" and an access_note. Not for Docker apps. |
| <sub>requires_electrs                   | <sub>false | <sub>This indicates a dependency on Electrum Server. If true, Electrum Server must be enabled and running before the app can be enabled and started. |
| <sub>requires_lightning                 | <sub>true | <sub>This indicates a dependency on Lightning. If true, Lightning must be setup and running before the app can be enabled and started. |
| <sub>show_on_marketplace_page           | <sub>true | <sub>This toggles whether or not the app is displayed on the Marketplace page. Defaults to show_on_application_page. |
| <sub>show_on_application_page           | <sub>true | <sub>This toggles whether or not the app is displayed in the list of apps on the Manage Applications page. |
| <sub>show_on_homepage                   | <sub>true | <sub>This toggles whether or not the app is displayed as a tile on the homepage. |
| <sub>show_on_status_page                | <sub>true | <sub>This toggles whether or not the app is shown on the status page. All apps that have a log available should have this set to true. |
| <sub>hide_status_icon                   | <sub>false | <sub>This toggles whether or not the status icon (color dot) is displayed for the application. This should be false for all applications that run as a service. |
| <sub>log_file                          | <sub>App log | <sub>The log file shown on the status and app pages. Defaults to the app's log file if one exists. |
| <sub>journalctl_log_name               | <sub>null | <sub>The systemd unit to read logs from with journalctl, used when the app has no log file. |
| <sub>app_tile_name                      | <sub>"Sample Application" | <sub>This defines the display name of the application on the app tile on the home page. Some apps require a shorter name to fit on the app tile. |
| <sub>app_tile_running_status_text       | <sub>"Running" | <sub>This defines the status text of an application when it has been enabled and is running properly according to systemd. |
| <sub>app_tile_button_text               | <sub>"Info" | <sub>This defines the text of the link displayed in the application tile on the home page. |
| <sub>app_tile_button_href               | <sub>"/app/sampleapp/info" | <sub>This defines the destination of the link displayed on the application tile on the home page. It can be a website, "/app/sampleapp/info", "/bitcoin" or "/lnd". |
| <sub>app_tile_button_open_app_directly | <sub>false | <sub>Makes the app tile button open the app itself instead of app_tile_button_href. Requires a port to be set. |
| <sub>always_open_with_https           | <sub>false | <sub>Makes the Open buttons use https_port even when the web UI is opened over HTTP, for an app whose login only works over HTTPS. |
| <sub>app_tile_button_always_shown | <sub>false | <sub>Shows the app tile button on the home page even while the app is disabled, instead of an Enable button. For apps whose own page has an on/off control. |
| <sub>app_page_show_open_button          | <sub>true | <sub>This toggles whether or not the Open button is displayed on the application page. It should be true for web-based applications. |
| <sub>app_page_content                   | <sub>Sample Data | <sub>This defines the application page content if using the generic application page (ex. /app/[app]/info). It is a list of dictionaries with two items - heading and content. Content can be a list of string to be displayed as paragraphs. |
| <sub>app_page_secret                    | <sub>None | <sub>A value the app page shows after the owner enters the MyNode password, such as a code to pair a phone: `{"title": "Connection String", "file": "connection_string.txt"}`. The file is in the app's data folder (/mnt/hdd/mynode/[app]), where the app writes it. |
| <sub>app_page_additional_buttons       | <sub>[] | <sub>Extra buttons on the app page. A list of dictionaries with a title and an href, which can be a website, "/app/sampleapp/info", "/bitcoin" or "/lnd". |
| <sub>login_optional_since               | <sub>"" | <sub>The first version of the app that the MyNode login can be turned off for in Settings, for example "v1.2.0" (see Turning off the MyNode login). Leave it out for an app that needs the MyNode login. |
| <sub>login_username                     | <sub>"" | <sub>The username shown on the app page next to the app password, for apps whose pre script sets a password with save_app_default_password (see mynode_functions.sh). |
| <sub>can_uninstall                      | <sub>true | <sub>Indicates if the application can be uninstalled. |
| <sub>can_reinstall                      | <sub>true | <sub>Indicates if the application can be re-installed. |
| <sub>can_enable_disable                 | <sub>true | <sub>Indicates if the application is a service that can be enabled and disabled. Set to false for CLI tools. |
| <sub>data_manageable                    | <sub>false | <sub>Shows a Reset Data button on the app page, which deletes the app's data folder (/mnt/hdd/mynode/[app]). |
| <sub>is_beta                            | <sub>false | <sub>Indicates if an app is "beta" quality. If true, adds a beta icon in the UI. |
| <sub>is_premium                         | <sub>false | <sub>Indicates if this app is available only for premium users. |
| <sub>is_deprecated                      | <sub>false | <sub>Marks an app as retired. It is hidden from the Marketplace unless installed, and installed copies show a Deprecated badge and the deprecated_reason. |
| <sub>deprecated_reason                  | <sub>"" | <sub>Why the app is deprecated and what users should do. Shown on the app's Marketplace page. |
| <sub>homepage_section                   | <sub>apps | <sub>The homepage section the app tile is shown in. |
| <sub>homepage_order                     | <sub>91 | <sub>This dictates the order of apps shown on the home page. Should be 91+. |
| <sub>app_type                           | <sub>custom | <sub>This indicates the type of application. For future use. |
| <sub>sdk_version                        | <sub>2 | <sub>The app format version. New apps use 2. |

The full sample is in [../app_sdk/sampleapp/sampleapp.json](../app_sdk/sampleapp/sampleapp.json).
