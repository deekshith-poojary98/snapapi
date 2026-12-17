"""Start the server under test for a run: ``--serve`` / ``--wait-for``.

``--serve "uvicorn app:app --port {port}"`` starts the command in a shell.
``{port}`` is replaced with a free local port, which is also passed to the
server as ``$PORT`` and to the suites as ``${BASE_URL}``. ``--wait-for`` polls a
path or URL until it answers 2xx/3xx; without it, SnapAPI waits until the port
accepts connections. The server and its child processes are stopped when the
run ends, whether it passed, failed, or was interrupted.
"""

from __future__ import annotations

import os
import re
import signal
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from snapapi.exceptions import SnapAPIError

DEFAULT_WAIT_TIMEOUT = 30.0
POLL_INTERVAL = 0.2
STOP_GRACE_SECONDS = 5.0
LOG_TAIL_LINES = 20


def parse_wait_timeout(raw):
    """``30``, ``30s``, ``500ms`` or ``2m`` -> seconds."""
    if raw is None:
        return DEFAULT_WAIT_TIMEOUT
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(ms|s|m)?\s*", str(raw).lower())
    if not match:
        raise SnapAPIError(f"Invalid --wait-timeout {raw!r} (use e.g. 30s, 500ms, 2m)")
    value = float(match.group(1))
    unit = match.group(2) or "s"
    seconds = value / 1000.0 if unit == "ms" else value * 60.0 if unit == "m" else value
    if seconds <= 0:
        raise SnapAPIError("--wait-timeout must be greater than 0")
    return seconds


def free_port(host="127.0.0.1"):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


@contextmanager
def serve(command, wait_for=None, wait_timeout=None, log_path=None, announce=None):
    """Run ``command`` for the duration of the ``with`` block.

    Yields the base URL (``http://127.0.0.1:<port>``) when the command uses
    ``{port}``, else ``None``.
    """
    timeout = parse_wait_timeout(wait_timeout)
    port = None
    base_url = None
    if "{port}" in command:
        port = free_port()
        base_url = f"http://127.0.0.1:{port}"
        command = command.replace("{port}", str(port))
    ready_url = _ready_url(wait_for, base_url)

    log_path = Path(log_path or Path.cwd() / ".snapapi" / "serve.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    if port is not None:
        env["PORT"] = str(port)
    if announce:
        announce(f"serving: {command}  (log: {log_path})")

    with open(log_path, "wb") as log:
        proc = _start(command, env, log)
        previous_sigterm = _raise_on_sigterm()
        try:
            _wait_until_ready(proc, ready_url, port, timeout, log_path)
            yield base_url
        finally:
            _restore_sigterm(previous_sigterm)
            _stop(proc)


def _ready_url(wait_for, base_url):
    if not wait_for:
        return None
    if re.match(r"^https?://", wait_for, re.IGNORECASE):
        return wait_for
    if base_url is None:
        raise SnapAPIError("--wait-for with a path needs {port} in --serve; otherwise pass a full URL")
    return base_url + ("" if wait_for.startswith("/") else "/") + wait_for


def _start(command, env, log):
    kwargs = {"shell": True, "env": env, "stdin": subprocess.DEVNULL, "stdout": log, "stderr": subprocess.STDOUT}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        # Own process group, so stopping it also stops what the shell started.
        kwargs["start_new_session"] = True
    try:
        return subprocess.Popen(command, **kwargs)
    except OSError as exc:
        raise SnapAPIError(f"--serve could not start {command!r}: {exc}") from exc


def _wait_until_ready(proc, ready_url, port, timeout, log_path):
    if ready_url is None and port is None:
        return
    import requests

    deadline = time.monotonic() + timeout
    last_problem = "no answer yet"
    while True:
        code = proc.poll()
        if code is not None:
            raise SnapAPIError(
                f"--serve command exited with code {code} before it was ready" + _log_tail(log_path)
            )
        if ready_url is not None:
            try:
                response = requests.get(ready_url, timeout=2)
                if response.status_code < 400:
                    return
                last_problem = f"HTTP {response.status_code}"
            except requests.RequestException as exc:
                last_problem = type(exc).__name__
        else:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    return
            except OSError as exc:
                last_problem = str(exc) or type(exc).__name__
        if time.monotonic() >= deadline:
            target = ready_url or f"port {port}"
            raise SnapAPIError(
                f"--serve: {target} was not ready after {timeout:g}s ({last_problem})" + _log_tail(log_path)
            )
        time.sleep(POLL_INTERVAL)


def _stop(proc):
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        proc.wait(timeout=STOP_GRACE_SECONDS)
        return
    _signal_group(proc, signal.SIGTERM)
    try:
        proc.wait(timeout=STOP_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        _signal_group(proc, signal.SIGKILL)
        proc.wait()


def _signal_group(proc, sig):
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass


def _raise_on_sigterm():
    """Turn SIGTERM (e.g. a CI job being cancelled) into SystemExit so the
    server is still stopped. Only possible on the main thread."""
    if os.name == "nt":
        return None
    try:
        return signal.signal(signal.SIGTERM, _on_sigterm)
    except ValueError:
        return None


def _on_sigterm(signum, frame):
    raise SystemExit(128 + signum)


def _restore_sigterm(previous):
    if previous is None:
        return
    try:
        signal.signal(signal.SIGTERM, previous)
    except ValueError:
        pass


def _log_tail(log_path):
    try:
        lines = Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    if not lines:
        return f"\n  (no server output; log: {log_path})"
    tail = "\n".join("    " + line for line in lines[-LOG_TAIL_LINES:])
    return f"\n  last server output ({log_path}):\n{tail}"


__all__ = ["serve", "free_port", "parse_wait_timeout"]
