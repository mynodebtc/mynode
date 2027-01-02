# Makes the nginx config of an app from the "nginx" setting in its JSON file.
#
# nginx serves http_port and https_port, or the one of them the app has. Requests need a MyNode login
# and go to the app on 127.0.0.1:internal_port, or to a folder of static files. The settings:
#   root          The folder of static files, in the app's install folder
#   login         false for an app that is opened without the MyNode login
#   paths         Paths that go to another port of the app, or one of an app it depends on
#   local_paths   Paths that only the device itself can open, on http_port and without the login
#   closed_paths  Paths that nobody can open through nginx, with everything below them, in upper or
#                 lower case. "/" is only the start page.
#   links         false for an app that links elsewhere and bookmarks open at its start page only
#   frames        true for an app that pages elsewhere can show in a frame. Needs login false.
import re

# websocket was needed for WebSockets before. They always work now, and it does nothing.
NGINX_SETTINGS = ["root", "login", "paths", "local_paths", "closed_paths", "links", "frames", "websocket"]
NGINX_ROOT_REGEX = re.compile(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*")
NGINX_PATH_REGEX = re.compile(r"/[A-Za-z0-9_-][A-Za-z0-9_./-]*")

def to_port(value):
    try:
        port = int(value)
    except (TypeError, ValueError):
        return None
    if port < 1 or port > 65535:
        return None
    return port

def is_nginx_path(path):
    # MyNode's login uses the paths that start with /mynode_
    return isinstance(path, str) and NGINX_PATH_REGEX.fullmatch(path) != None and not path.startswith("/mynode_")

# Returns the reasons the settings cannot be used, or an empty list
def get_app_nginx_errors(app):
    settings = app.get("nginx")
    if not isinstance(settings, dict):
        return ["nginx must be an object, such as {}"]

    errors = []
    for key in settings:
        if key not in NGINX_SETTINGS:
            errors.append("nginx has unknown setting {}".format(key))
    for key in ["login", "links", "frames", "websocket"]:
        if not isinstance(settings.get(key, True), bool):
            errors.append("nginx {} must be true or false".format(key))
    # The MyNode login does both
    if settings.get("login", True) and settings.get("frames", False):
        errors.append("nginx frames needs login false")
    if not settings.get("login", True) and not settings.get("links", True):
        errors.append("nginx links needs the MyNode login")

    root = settings.get("root", "")
    if not isinstance(root, str) or (root != "" and (NGINX_ROOT_REGEX.fullmatch(root) == None or ".." in root.split("/"))):
        errors.append("nginx root must be a folder inside the app's install folder, such as \"build\"")

    paths = settings.get("paths", {})
    if not isinstance(paths, dict) or not all(is_nginx_path(p) and to_port(paths[p]) != None for p in paths):
        errors.append("nginx paths must have a port for each path, such as {\"/api/\": 13334}")
    exact_paths = []
    for key in ["local_paths", "closed_paths"]:
        values = settings.get(key, [])
        if not isinstance(values, list) or not all(is_nginx_path(p) or (key == "closed_paths" and p == "/") for p in values):
            errors.append("nginx {} must be a list of paths, such as [\"/notify\"]".format(key))
        else:
            exact_paths += values
    if len(set(exact_paths)) != len(exact_paths):
        errors.append("nginx has a path twice in local_paths and closed_paths")

    if re.fullmatch(r"[a-z0-9_]+", str(app.get("short_name", ""))) == None:
        errors.append("nginx needs a short_name of lowercase letters, digits and underscores")
    ports = [app.get(key) for key in ["http_port", "https_port"] if app.get(key) not in [None, ""]]
    if not ports or not all(to_port(port) != None for port in ports):
        errors.append("nginx needs http_port, https_port or both")
    if (root == "" or settings.get("local_paths")) and to_port(app.get("internal_port")) == None:
        errors.append("nginx needs internal_port, or root for static files")
    return errors

def get_app_nginx_location(app, is_https, path, port):
    settings = app["nginx"]
    lines = ["", "    location {} {{".format(path)]
    login = settings.get("login", True)
    if login:
        lines.append("        auth_request /mynode_auth_check;")
    if port == None:
        lines.append("        root /opt/mynode/{}/{};".format(app["short_name"], settings["root"]))
        # Only files of the app itself: a link in the folder is not followed
        lines.append("        disable_symlinks on from=/opt/mynode/{};".format(app["short_name"]))
        lines.append("        index index.html index.htm;")
        # Pages of the app that are not files are made by its start page
        lines.append("        try_files $uri $uri/ /index.html =404;")
        return lines + ["    }"]

    # nginx looks at closed_paths and local_paths after it has worked out "..", "//" and "%2F" in the
    # address. An app with these settings gets that address too, and not the one that was asked for.
    address = path if settings.get("closed_paths") or settings.get("local_paths") else ""
    lines.append("        proxy_pass http://127.0.0.1:{}{};".format(port, address))
    lines.append("        proxy_http_version 1.1;")
    lines.append("        proxy_set_header Upgrade $http_upgrade;")
    lines.append("        proxy_set_header Connection $connection_upgrade;")
    if login:
        # Some answers take long, such as a wallet's rescan or a signature on a hardware wallet
        lines.append("        proxy_read_timeout 600s;")
    if is_https:
        lines.append("        include /etc/nginx/mynode/mynode_ssl_proxy_params.conf;")
    else:
        lines.append("        proxy_set_header Host $http_host;")
        lines.append("        proxy_set_header X-Real-IP $remote_addr;")
        lines.append("        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;")
        lines.append("        proxy_set_header Cookie $mynode_proxy_cookie;")
    lines.append("        proxy_set_header X-Forwarded-Host $http_host;")
    return lines + ["    }"]

def get_app_nginx_server(app, is_https):
    name = app["short_name"]
    settings = app["nginx"]
    login = settings.get("login", True)
    log_name = name if is_https else name + "_http"
    lines = ["", "# HTTPS" if is_https else "# HTTP", "server {"]
    if is_https:
        lines.append("    listen {} ssl;".format(to_port(app["https_port"])))
        lines.append("    server_name {};".format(name))
        lines.append("    include /etc/nginx/mynode/mynode_ssl_params.conf;")
        lines.append("    include /etc/nginx/mynode/mynode_ssl_cert_key.conf;")
    else:
        lines.append("    listen {};".format(to_port(app["http_port"])))
        lines.append("    server_name {}http;".format(name))
    lines.append("")
    lines.append("    access_log /var/log/nginx/access_{}.log mynode_noquery;".format(log_name))
    lines.append("    error_log /var/log/nginx/error_{}.log;".format(log_name))
    lines.append("    client_max_body_size {};".format("32m" if login else "5m"))
    lines.append("")
    if login:
        lines.append("    include /etc/nginx/mynode/mynode_session_auth.conf;")
    else:
        lines.append("    include /etc/nginx/mynode/mynode_host_check.conf;")
        if not settings.get("frames", False):
            lines.append("    add_header Content-Security-Policy \"frame-ancestors 'self'\" always;")

    if settings.get("closed_paths") or settings.get("local_paths"):
        # No backslash in the address: some apps take it for a slash
        lines += ["", "    location ~ \\x5c {", "        return 403;", "    }"]
    for path in settings.get("closed_paths", []):
        match = "= /" if path == "/" else "~* ^{}(/|$)".format(re.escape(path.rstrip("/")))
        lines += ["", "    location {} {{".format(match), "        return 403;", "    }"]
    if not is_https:
        for path in settings.get("local_paths", []):
            lines += ["", "    location = {} {{".format(path), "        allow 127.0.0.1;", "        deny all;",
                      "        proxy_pass http://127.0.0.1:{}{};".format(to_port(app["internal_port"]), path),
                      "        proxy_set_header Cookie $mynode_proxy_cookie;", "    }"]
    paths = settings.get("paths", {})
    for path in sorted(paths):
        lines += get_app_nginx_location(app, is_https, path, to_port(paths[path]))
    port = to_port(app["internal_port"]) if settings.get("root", "") == "" else None
    lines += get_app_nginx_location(app, is_https, "/", port)
    lines.append("}")
    return lines

# The ports of the app's containers that are not web pages ("tcp_ports" in its docker setting), as
# port: the port on localhost that mynode-app-docker publishes it on
def get_app_tcp_ports(app):
    block = app.get("docker")
    containers = block.get("containers", [block]) if isinstance(block, dict) else []
    extra_ports = [to_port(port) for port in app.get("extra_ports") or []]
    web_ports = [to_port(app.get("http_port")), to_port(app.get("https_port"))]
    ports = {}
    for container in containers if isinstance(containers, list) else []:
        tcp_ports = container.get("tcp_ports") if isinstance(container, dict) else None
        for port in map(to_port, tcp_ports if isinstance(tcp_ports, dict) else {}):
            if port in extra_ports and port not in web_ports and to_port(port + 10000) != None:
                ports[port] = port + 10000
    return ports

# Returns the text of mynode_app_tcp_ports.conf, for the stream block in https_electrs.conf. nginx has
# the ports of installed apps only: something else on the device may use the others. Each server is on
# a line of its own, which mynode_check_nginx_app_ports.sh removes when its port is in use.
def get_app_tcp_config(apps):
    lines = ["# Made by MyNode from the tcp_ports settings of installed apps. Changes made here are lost."]
    for app in apps:
        if not app.get("is_installed") or app.get("package_errors"):
            continue
        for port, local_port in sorted(get_app_tcp_ports(app).items()):
            lines.append("server {{ listen {}; proxy_pass 127.0.0.1:{}; }}".format(port, local_port))
    return "\n".join(lines) + "\n"

# Returns the text of https_<short_name>.conf, or None when the settings cannot be used
def get_app_nginx_config(app):
    if get_app_nginx_errors(app):
        return None
    lines = ["# Made by MyNode from the nginx setting of {}.json. Changes made here are lost.".format(app["short_name"])]
    if app.get("http_port") not in [None, ""]:
        lines += get_app_nginx_server(app, False)
    if app.get("https_port") not in [None, ""]:
        lines += get_app_nginx_server(app, True)
    return "\n".join(lines) + "\n"
