"""Render the Compose deployment for the live API and its retained images."""

import base64
import re


HTTPD = "httpd:2.4-alpine@sha256:32bd0639bcc4917ef1fd9363a1d9dd2dd9c498565118b062a10d51e43a5c3a24"

HTTPD_CONFIG = """\
ServerRoot /usr/local/apache2
LoadModule mpm_event_module modules/mod_mpm_event.so
LoadModule unixd_module modules/mod_unixd.so
LoadModule authz_core_module modules/mod_authz_core.so
LoadModule rewrite_module modules/mod_rewrite.so
LoadModule proxy_module modules/mod_proxy.so
LoadModule proxy_http_module modules/mod_proxy_http.so
LoadModule headers_module modules/mod_headers.so
DefaultRuntimeDir /tmp
PidFile /tmp/httpd.pid
Listen 8080
ServerName localhost
User #1000
Group #1000
ErrorLog /dev/stderr
LogLevel crit
ServerSignature Off
ServerTokens Prod
TraceEnable Off
AllowEncodedSlashes NoDecode
MergeSlashes Off
ProxyRequests Off
ProxyAddHeaders Off
RewriteEngine On
ErrorDocument 404 "Route not found"
Header always set Cache-Control "no-store" "expr=%{REQUEST_STATUS} >= 400 && -z %{note:proxy-status}"
"""


def check_image(image: str) -> None:
    if not isinstance(image, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError(f"expected a full local image ID: {image!r}")


def check_version(version: str) -> None:
    if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+-]{0,127}", version):
        raise ValueError(f"invalid data version: {version!r}")


def _service_name(image: str) -> str:
    check_image(image)
    digest = bytes.fromhex(image.removeprefix("sha256:"))
    return "r-" + base64.b32encode(digest).decode("ascii").rstrip("=").lower()


def compose(pins: dict[str, str], live_image: str, port: int) -> dict:
    """Return a Compose project. Port zero requests a free loopback port."""
    if not 0 <= port <= 65535:
        raise ValueError("port must be in the range 0 to 65535")
    origins = {image: _service_name(image) for image in sorted({live_image, *pins.values()})}
    routes = [(path, path, live_image) for path in ("/healthz", "/openapi.json", "/v1/")]
    for version, image in sorted(pins.items()):
        check_version(version)
        routes.append((f"/v1@{version}/", "/v1/", image))

    config = [HTTPD_CONFIG]
    for public, target, image in routes:
        # Both the original request target and Apache's normalized path must
        # select the same mount. Everything outside these mounts receives 404.
        path = re.escape(public)
        exact = not public.endswith("/")
        raw_end = r"(?=[?\s])" if exact else ""
        path_end = "$" if exact else ""
        config.extend([
            f'RewriteCond "%{{THE_REQUEST}}" "^[^ ]+ +{path}{raw_end}"',
            f'RewriteRule "^{path}{path_end}" "-" [END]',
            # Re-resolve the image-specific DNS name on every new request.
            f'ProxyPass "{public}" "http://{origins[image]}:3000{target}" nocanon disablereuse=On retry=0',
        ])
    config.append('RewriteRule "^" "-" [R=404,END]\n')
    services = {
        name: {"image": image, "pull_policy": "never", "read_only": True}
        for image, name in origins.items()
    }
    services["gateway"] = {
        "image": HTTPD,
        # Compose cannot mount inline configs into a read-only container.
        # Pass the file as one argument and write it only to the private tmpfs.
        "command": [
            "/bin/sh", "-ec",
            'printf "%s" "$$1" > /tmp/httpd.conf\nexec httpd -DFOREGROUND -f /tmp/httpd.conf',
            "httpd", "\n".join(config),
        ],
        "user": "1000:1000",
        "read_only": True,
        "tmpfs": ["/tmp"],
        "ports": [f"127.0.0.1:{port or ''}:8080"],
    }
    return {"services": services}
