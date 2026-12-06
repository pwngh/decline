"""Render the Compose deployment for the live API and its retained images."""

import base64
import re


HAPROXY = "haproxy:3.2-alpine@sha256:6e68cf7542cc9e23f052ce6bf95af9d3373685fe1f766caa58a6620188f34099"

CONFIG = """\
defaults
    mode http
    timeout connect 2s
    timeout client 60s
    timeout server 60s
    retries 0

resolvers docker
    nameserver dns 127.0.0.11:53
    hold valid 1s
    hold nx 1s

frontend gateway
    bind :8080
    http-response set-var(txn.from_origin) bool(true)
    http-after-response set-header Cache-Control no-store unless { var(txn.from_origin) -m found }"""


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
    live = origins[live_image]
    config = [
        CONFIG,
        f"    use_backend {live} if {{ path_beg /v1/ }} || {{ path /healthz /openapi.json }}",
    ]
    for version, image in sorted(pins.items()):
        check_version(version)
        config.append(f"    use_backend {origins[image]} if {{ path_beg /v1@{version}/ }}")
    config.extend([
        "    default_backend missing",
        "",
        "backend missing",
        """    http-request return status 404 content-type application/json string '{"error":"route_not_found"}'""",
    ])

    services = {}
    networks = {}
    for image, name in origins.items():
        # Only this immutable image and the gateway join its network. A
        # cached address cannot be reassigned to another release on it.
        networks[name] = {}
        services[name] = {
            "image": image, "pull_policy": "never", "read_only": True,
            "restart": "unless-stopped", "networks": [name],
        }
        config.extend([
            "",
            f"backend {name}",
            r"    http-request replace-path ^/v1@[^/]+/(.*) /v1/\1",
            f"    server origin {name}:3000 resolvers docker init-addr libc,none resolve-prefer ipv4",
        ])
    services["gateway"] = {
        "image": HAPROXY,
        # Compose cannot mount inline configs into a read-only container.
        # Pass each line literally and write the config only to this tmpfs.
        "entrypoint": [
            "/bin/sh", "-ec",
            'printf "%s\\n" "$$@" > /tmp/haproxy.cfg\nexec haproxy -db -f /tmp/haproxy.cfg',
            "haproxy", *config,
        ],
        "user": "1000:1000",
        "read_only": True,
        "restart": "unless-stopped",
        "tmpfs": ["/tmp"],
        "networks": list(networks),
        "ports": [f"127.0.0.1:{port or ''}:8080"],
    }
    return {"services": services, "networks": networks}
