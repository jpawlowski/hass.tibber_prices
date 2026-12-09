"""Ports for script/develop, so several instances on one host never share one unnoticed.

    dev_ports.py http --config-dir DIR [--fixed]   choose the HTTP port and write it into DIR/.storage/http
    dev_ports.py debugpy                           choose the debugpy port
    dev_ports.py wait PORT...                      give a stopped instance a moment to release its ports

http and debugpy print the port, or end with status 1 when the one asked for (HA_PORT, HA_DEBUGPY_PORT) is taken.
"""

import argparse
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import time
from typing import Any

from ha_cli.instance import run_state

HTTP_PORT = 8123
DEBUGPY_PORT = 5678
SEARCH = 100
# Beside the store it describes, so script/setup/reset and a copied environment take both.
MARKER = "dev_http_port"


class PortError(Exception):
    """No usable port; the message says what to do."""


def is_free(port: int) -> bool:
    """Whether nothing answers on port and it can be bound."""
    # A bind alone is not enough: macOS lets 0.0.0.0 bind beside a 127.0.0.1 listener, such as a forwarded port,
    # which then receives what is meant for localhost.
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as client:
                client.settimeout(0.5)
                if client.connect_ex((host, port)) == 0:
                    return False
        except OSError:
            continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            # Must stay the wildcard, as Home Assistant and debugpy bind it: a narrower address misses taken ports.
            # CodeQL's py/bind-socket-all-network-interfaces is a false positive here, as nothing ever listens.
            server.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True


def requested_port(variable: str) -> int | None:
    """The port the environment variable asks for, if it is set."""
    value = os.environ.get(variable)
    if not value:
        return None
    if not value.isdecimal() or not 0 < int(value) < 65536:
        raise PortError(f"{variable}={value} is not a port number")
    return int(value)


def exactly(port: int, hint: str) -> int:
    """Return port, or fail when something else uses it."""
    if not is_free(port):
        raise PortError(f"port {port} is in use by another process, which is left running. {hint}")
    return port


def first_free(start: int) -> int:
    """The first free port from start on."""
    for port in range(start, start + SEARCH):
        if is_free(port):
            return port
    raise PortError(f"no free port between {start} and {start + SEARCH - 1}")


def read_json(path: Path) -> Any:
    """The decoded file, or None when it is missing or not JSON."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None


def write_json(path: Path, content: Any) -> None:
    """Replace path atomically, readable by the owner only."""
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(content, stream, indent=2)
        Path(name).replace(path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def http_port(config_dir: Path, *, fixed: bool) -> int:
    """Choose the HTTP port and make the store say it, the only place Home Assistant reads it from.

    A stored port other than 8123 that this script did not write was set under Settings > System > Network: it is
    used or the start fails, and it comes back after a run with another HA_PORT.
    """
    # A running instance would overwrite what is written here.
    if run_state(config_dir / ".ha_run.lock").running:
        raise PortError(f"Home Assistant is already running on {config_dir}/ — stop it first")
    store_file = config_dir / ".storage" / "http"
    store = read_json(store_file)
    if store is None:
        raise PortError(f"{store_file} is missing or unreadable — run script/setup/seed-http-config")
    data = store["data"]
    stable = data.get("stable", data)
    pending = data.get("pending")
    # Home Assistant starts with a pending config until that one has failed its trial.
    trial = pending if pending and pending.get("error") is None else None
    stored = (trial or stable).get("server_port", HTTP_PORT)

    marker_file = store_file.with_name(MARKER)
    marker = read_json(marker_file) or {}
    preferred = marker.get("preferred", stored) if marker.get("written") == stored else stored

    if (requested := requested_port("HA_PORT")) is not None:
        port = exactly(requested, "Choose another HA_PORT, or leave it unset.")
    elif preferred != HTTP_PORT:
        port = exactly(preferred, "It is the port set under Settings > System > Network; HA_PORT=<port> overrides it.")
    elif fixed:
        port = exactly(HTTP_PORT, "This container forwards only that one — stop what holds it, or set HA_PORT.")
    else:
        port = first_free(HTTP_PORT)

    if port != stored:
        for slot in (stable, trial):
            if slot is not None:
                slot["server_port"] = port
        write_json(store_file, store)
    write_json(marker_file, {"written": port, "preferred": preferred})
    return port


def debugpy_port() -> int:
    """Choose the port the debugpy integration listens on."""
    if (requested := requested_port("HA_DEBUGPY_PORT")) is not None:
        return exactly(requested, "Choose another HA_DEBUGPY_PORT, or leave it unset.")
    return first_free(DEBUGPY_PORT)


def wait_until_free(ports: list[int], seconds: float = 5.0) -> None:
    """Return once every port is free, or after seconds: someone else may hold one."""
    deadline = time.monotonic() + seconds
    while not all(is_free(port) for port in ports) and time.monotonic() < deadline:
        time.sleep(0.2)


def main(argv: list[str] | None = None) -> int:
    """Run one of the three commands."""
    parser = argparse.ArgumentParser(prog="dev_ports.py")
    sub = parser.add_subparsers(dest="command", required=True)
    http = sub.add_parser("http")
    http.add_argument("--config-dir", type=Path, required=True)
    http.add_argument("--fixed", action="store_true")
    sub.add_parser("debugpy")
    sub.add_parser("wait").add_argument("ports", type=int, nargs="+")
    args = parser.parse_args(argv)

    try:
        if args.command == "wait":
            wait_until_free(args.ports)
        elif args.command == "http":
            print(http_port(args.config_dir, fixed=args.fixed))
        else:
            print(debugpy_port())
    except PortError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
