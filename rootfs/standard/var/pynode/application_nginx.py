# Makes the nginx config of an app from its settings, for apps that set "nginx" instead of
# shipping nginx/https_<short_name>.conf.
#
# The config is the usual one: nginx serves http_port and https_port, both require a MyNode
# login, and requests go to the app on 127.0.0.1:internal_port or to a folder of static files.
import re

NGINX_SETTINGS = ["websocket", "root"]
NGINX_ROOT_REGEX = re.compile(r"^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$")

def to_port(value):
    try:
        port = int(value)
    except (TypeError, ValueError):
        return None
    if port < 1 or port > 65535:
        return None
    return port

# Returns the reasons the settings cannot be used, or an empty list
def get_app_nginx_errors(app):
    settings = app.get("nginx")
    if not isinstance(settings, dict):
        return ["nginx must be an object, such as {} or {\"websocket\": true}"]

    errors = []
    for key in settings:
        if key not in NGINX_SETTINGS:
            errors.append("nginx has unknown setting {}".format(key))
    if not isinstance(settings.get("websocket", False), bool):
        errors.append("nginx websocket must be true or false")
    root = settings.get("root", "")
    if not isinstance(root, str):
        errors.append("nginx root must be a folder name")
    elif root != "" and (not NGINX_ROOT_REGEX.match(root) or ".." in root.split("/")):
        errors.append("nginx root must be a folder inside the app's install folder, such as \"build\"")

    if not re.match(r"^[a-z0-9_]+$", str(app.get("short_name", ""))):
        errors.append("nginx needs a short_name of lowercase letters, digits and underscores")
    if to_port(app.get("http_port")) == None or to_port(app.get("https_port")) == None:
        errors.append("nginx needs http_port and https_port")
    if not isinstance(root, str) or root == "":
        if to_port(app.get("internal_port")) == None:
            errors.append("nginx needs internal_port, or root for static files")
    return errors

def get_app_nginx_location(app, is_https):
    settings = app["nginx"]
    lines = ["        auth_request /mynode_auth_check;"]
    if settings.get("root", "") != "":
        lines.append("        root /opt/mynode/{}/{};".format(app["short_name"], settings["root"]))
        lines.append("        index index.html index.htm;")
        return lines

    lines.append("        proxy_pass http://127.0.0.1:{};".format(to_port(app["internal_port"])))
    if settings.get("websocket", False):
        lines.append("        proxy_http_version 1.1;")
        lines.append("        proxy_set_header Upgrade $http_upgrade;")
        lines.append("        proxy_set_header Connection $connection_upgrade;")
    if is_https:
        lines.append("        include /etc/nginx/mynode/mynode_ssl_proxy_params.conf;")
    else:
        lines.append("        proxy_set_header Host $http_host;")
        lines.append("        proxy_set_header X-Real-IP $remote_addr;")
        lines.append("        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;")
        lines.append("        proxy_set_header Cookie $mynode_proxy_cookie;")
    return lines

# Returns the text of https_<short_name>.conf, or None when the settings cannot be used
def get_app_nginx_config(app):
    if get_app_nginx_errors(app):
        return None

    name = app["short_name"]
    lines = []
    lines.append("# Made by MyNode from the nginx setting of {}.json. Both ports require a MyNode login.".format(name))
    lines.append("")
    lines.append("# HTTP")
    lines.append("server {")
    lines.append("    listen {};".format(to_port(app["http_port"])))
    lines.append("    server_name {}http;".format(name))
    lines.append("")
    lines.append("    access_log /var/log/nginx/access_{}_http.log;".format(name))
    lines.append("    error_log /var/log/nginx/error_{}_http.log;".format(name))
    lines.append("")
    lines.append("    include /etc/nginx/mynode/mynode_session_auth.conf;")
    lines.append("")
    lines.append("    location / {")
    lines += get_app_nginx_location(app, False)
    lines.append("    }")
    lines.append("}")
    lines.append("")
    lines.append("# HTTPS")
    lines.append("server {")
    lines.append("    listen {} ssl;".format(to_port(app["https_port"])))
    lines.append("    server_name {};".format(name))
    lines.append("")
    lines.append("    include /etc/nginx/mynode/mynode_ssl_params.conf;")
    lines.append("    include /etc/nginx/mynode/mynode_ssl_cert_key.conf;")
    lines.append("")
    lines.append("    access_log /var/log/nginx/access_{}.log;".format(name))
    lines.append("    error_log /var/log/nginx/error_{}.log;".format(name))
    lines.append("")
    lines.append("    include /etc/nginx/mynode/mynode_session_auth.conf;")
    lines.append("")
    lines.append("    location / {")
    lines += get_app_nginx_location(app, True)
    lines.append("    }")
    lines.append("}")
    return "\n".join(lines) + "\n"
