import os
import shlex
import sys
import time

import pytest

from snapapi.cli import main
from snapapi.exceptions import SnapAPIError
from snapapi.serve import parse_wait_timeout

SERVER = """
import http.server, os, sys, time
open(sys.argv[1], "w").write(str(os.getpid()))
delay = float(sys.argv[2]) if len(sys.argv) > 2 else 0
time.sleep(delay)

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"ok": true}' if self.path in ("/health", "/ping") else b'{}'
        self.send_response(200 if self.path != "/missing" else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass

http.server.HTTPServer(("127.0.0.1", int(os.environ["PORT"])), Handler).serve_forever()
"""

SUITE = """
SUITE: Served
URL: ${BASE_URL}
TEST: Ping
  GET: /ping
  EXPECT: status == 200
"""


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "server.py").write_text(SERVER, encoding="utf-8")
    (tmp_path / "ok.sapi").write_text(SUITE, encoding="utf-8")
    (tmp_path / "bad.sapi").write_text(SUITE.replace("status == 200", "status == 418"), encoding="utf-8")
    return tmp_path


def _command(project, delay=0):
    return " ".join(
        shlex.quote(part)
        for part in [sys.executable, str(project / "server.py"), str(project / "pid"), str(delay)]
    )


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _server_pid(project):
    return int((project / "pid").read_text(encoding="utf-8"))


def _gone(pid, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _alive(pid):
            return True
        time.sleep(0.05)
    return False


pytestmark = pytest.mark.skipif(os.name == "nt", reason="process-group checks are POSIX-only")


def test_serve_with_wait_for_runs_suite_and_stops_server(project, capsys):
    code = main(["ok.sapi", "--serve", _command(project) + " --port {port}", "--wait-for", "/health", "--no-color"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "1 passed" in out
    assert "serving:" in out
    assert _gone(_server_pid(project))


def test_serve_waits_for_port_without_wait_for(project, capsys):
    # The server sleeps before listening; the default wait is for the port.
    code = main(["ok.sapi", "--serve", _command(project, delay=0.5) + " {port}", "--no-color", "-q"])
    assert code == 0, capsys.readouterr()
    assert _gone(_server_pid(project))


def test_serve_stops_server_when_suite_fails(project, capsys):
    code = main(["bad.sapi", "--serve", _command(project) + " {port}", "--wait-for", "/health", "-q"])
    assert code == 1
    assert _gone(_server_pid(project))


def test_serve_reports_server_that_exits_during_startup(project, capsys):
    command = f"{shlex.quote(sys.executable)} -c \"print('boom: missing settings'); raise SystemExit(3)\" {{port}}"
    assert main(["ok.sapi", "--serve", command, "--wait-for", "/health"]) == 2
    err = capsys.readouterr().err
    assert "exited with code 3 before it was ready" in err
    assert "boom: missing settings" in err


def test_serve_times_out_and_stops_server(project, capsys):
    started = time.monotonic()
    code = main(["ok.sapi", "--serve", _command(project, delay=30) + " {port}", "--wait-timeout", "700ms"])
    assert code == 2
    assert time.monotonic() - started < 10
    assert "was not ready after 0.7s" in capsys.readouterr().err
    assert _gone(_server_pid(project))


def test_explicit_base_url_var_wins_over_served_port(project, capsys):
    code = main(
        ["ok.sapi", "--serve", _command(project) + " {port}", "--variable", "BASE_URL=http://127.0.0.1:9", "-q", "--timeout", "1"]
    )
    assert code == 1


def test_wait_for_without_serve_is_an_error(project, capsys):
    assert main(["ok.sapi", "--wait-for", "/health"]) == 2
    assert "need --serve" in capsys.readouterr().err


def test_wait_for_path_needs_port_placeholder(project, capsys):
    assert main(["ok.sapi", "--serve", "true", "--wait-for", "/health"]) == 2
    assert "needs {port}" in capsys.readouterr().err


@pytest.mark.parametrize(
    "raw, seconds",
    [(None, 30.0), ("45", 45.0), ("45s", 45.0), ("500ms", 0.5), ("2m", 120.0), (" 1.5S ", 1.5)],
)
def test_parse_wait_timeout(raw, seconds):
    assert parse_wait_timeout(raw) == seconds


@pytest.mark.parametrize("raw", ["soon", "0", "-1s", "10h"])
def test_parse_wait_timeout_rejects(raw):
    with pytest.raises(SnapAPIError):
        parse_wait_timeout(raw)


@pytest.mark.parametrize("sig", ["SIGTERM", "SIGINT"])
def test_serve_stops_server_when_snapapi_is_cancelled(project, sig):
    import signal
    import subprocess

    proc = subprocess.Popen(
        [sys.executable, "-m", "snapapi", "ok.sapi", "--serve", _command(project, delay=30) + " {port}", "--wait-timeout", "60s"],
        cwd=project,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    deadline = time.monotonic() + 10
    while not (project / "pid").exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    server_pid = _server_pid(project)
    assert _alive(server_pid)
    proc.send_signal(getattr(signal, sig))
    proc.wait(timeout=15)
    assert proc.returncode != 0
    assert _gone(server_pid)
