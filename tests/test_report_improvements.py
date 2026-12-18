"""The HTML report rework: redaction, full bodies, recorded checks, run details, the page."""

import json
import re

from snapapi.cli import main
from snapapi.redact import REPORT_BODY_LIMIT, redact_body, redact_json
from snapapi.reports import _command_line, build_report_payload
from tests.helpers import run_dsl


def _page_data(html):
    match = re.search(r'<script type="application/json" id="snapapi-data">(.*?)</script>', html, re.S)
    assert match, "page data script missing"
    return json.loads(match.group(1))


# --- redaction ---------------------------------------------------------------


def test_redact_json_hides_secret_keys_at_any_depth():
    value = {
        "username": "ada",
        "password": "Business1!",
        "token_type": "bearer",
        "expires_in": 900,
        "password_set": True,
        "user": {"api_key": "k-1", "profile": {"name": "Ada"}},
        "sessions": [{"refresh_token": "r-1", "id": 1}],
        "note": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl",
        "empty_secret": "",
    }
    out = redact_json(value)
    assert out["password"] == "***"
    assert out["user"]["api_key"] == "***"
    assert out["sessions"][0]["refresh_token"] == "***"
    assert out["note"] == "***"
    assert out["token_type"] == "bearer"
    assert out["expires_in"] == 900
    assert out["password_set"] is True
    assert out["user"]["profile"]["name"] == "Ada"
    assert out["sessions"][0]["id"] == 1
    assert out["empty_secret"] == ""
    assert value["password"] == "Business1!", "the input must not change"


def test_redact_body_handles_json_text_dicts_and_forms():
    assert "Business1!" not in redact_body('{"email": "a@b.c", "password": "Business1!"}')
    assert '"email": "a@b.c"' in redact_body('{"email": "a@b.c", "password": "Business1!"}')
    assert "hunter2" not in redact_body({"items": [{"password": "hunter2"}]})
    assert "hunter2" not in redact_body("password=hunter2&x=1")
    assert redact_body("plain text body") == "plain text body"


def test_report_body_limit_keeps_large_json_whole():
    body = json.dumps({"rows": [{"i": i, "text": "x" * 80} for i in range(600)]})
    assert len(body) > 2000
    assert redact_body(body).endswith("bytes)")
    whole = redact_body(body, limit=REPORT_BODY_LIMIT)
    assert json.loads(whole)["rows"][599]["i"] == 599


def test_run_details_command_hides_variable_values():
    line = _command_line(["suite.sapi", "-D", "API_KEY=topsecret", "--variable=PASS=x1", "-DTOKEN=abc", "--env", ".env"])
    assert "topsecret" not in line and "x1" not in line and "abc" not in line
    assert "API_KEY=***" in line and "--variable=PASS=***" in line and "-DTOKEN=***" in line
    assert line.startswith("snapapi suite.sapi")
    assert _command_line([]) == "snapapi"
    assert _command_line(None) is None


# --- checks recorded per request ---------------------------------------------


def test_requests_record_each_check_with_its_outcome(http_server):
    http_server.on("GET", "/items", json={"items": [{"id": 1}, {"id": 2}], "total": 2})
    result, _engine, _out = run_dsl(
        f"""
SUITE: Checks
URL: {http_server.base_url}
TEST: Items
  GET: /items
  EXPECT: status == 200
  EXPECT: json $.items length == 2
  EXPECT: json $.total == 3
"""
    )
    request = result.tests[0].requests[0].to_dict()
    texts = [(item["text"], item["ok"]) for item in request["checks"]]
    assert texts == [
        ("status == 200", True),
        ("json $.items length == 2", True),
        ("json $.total == 3", False),
    ]
    assert "expected 3, got 2" in request["checks"][2]["error"]
    assert request["url"].endswith("/items")


def test_checks_after_run_are_recorded_on_the_helper_request(http_server):
    http_server.on("POST", "/login", json={"access_token": "t-1"})
    result, _engine, _out = run_dsl(
        f"""
SUITE: Helpers
URL: {http_server.base_url}
HELPER: Sign in (name)
  POST: /login
  BODY: {{"name": "${{name}}", "password": "pw-123"}}
TEST: Uses helper
  RUN: Sign in("ada")
  EXPECT: status == 200
"""
    )
    request = result.tests[0].requests[0].to_dict()
    assert request["checks"] == [
        {"text": "status == 200", "ok": True, "error": None, "via": "after RUN Sign in"}
    ]
    assert "pw-123" not in json.dumps(request)
    assert "t-1" not in json.dumps(request)


# --- the page ----------------------------------------------------------------


def test_html_report_has_data_checks_meta_and_relative_paths(http_server, tmp_path, monkeypatch):
    big = {"rows": [{"i": i, "text": "y" * 80} for i in range(400)]}
    http_server.on("GET", "/big", json=big)
    http_server.on("POST", "/login", json={"access_token": "secret-token-value", "token_type": "bearer"})
    monkeypatch.chdir(tmp_path)
    (tmp_path / "suites").mkdir()
    suite = tmp_path / "suites" / "report.sapi"
    suite.write_text(
        f"""
SUITE: Report
URL: {http_server.base_url}
TEST: Login
TAG: auth
  POST: /login
  BODY: {{"email": "a@b.c", "password": "Business1!"}}
  EXPECT: status == 200
TEST: Big
  GET: /big
  EXPECT: json $.rows length == 999
""",
        encoding="utf-8",
    )
    html = tmp_path / "out" / "report.html"
    code = main([str(suite), "-q", "--no-color", "-D", "KEY=hush", "--report", f"html:{html}"])
    assert code == 1
    text = html.read_text(encoding="utf-8")

    for secret in ("Business1!", "secret-token-value", "hush"):
        assert secret not in text
    assert str(tmp_path) not in text
    assert "suites/report.sapi" in text
    assert "<pre class=\"body" not in text.split('<script type="application/json"', 1)[0]

    data = _page_data(text)
    login, big_req = data["requests"]
    assert login["method"] == "POST" and login["test"] == "t-0-0"
    assert json.loads(login["reqBody"])["password"] == "***"
    assert json.loads(big_req["respBody"])["rows"][399]["i"] == 399
    assert big_req["respHeaders"]

    assert 'id="t-0-1"' in text and 'data-status="failed"' in text
    assert "json $.rows length == 999" in text and "✗" in text and "✓" in text
    assert "Copy curl" in text
    assert "Slowest tests" in text and "Slowest requests" in text
    assert 'href="#s-0"' in text
    assert "prefers-color-scheme: dark" in text and "@media print" in text
    assert "KEY=***" in text
    assert "snapapi suites/report.sapi" in text
    assert http_server.base_url in text


def test_report_payload_carries_meta_and_base_url(http_server):
    http_server.on("GET", "/ok", json={})
    result, _engine, _out = run_dsl(
        f"""
SUITE: Meta
URL: {http_server.base_url}
TEST: Ok
  GET: /ok
"""
    )
    payload = build_report_payload([result], meta={"version": "x"})
    assert payload["meta"] == {"version": "x"}
    assert payload["suites"][0]["base_url"] == http_server.base_url
    assert "meta" not in build_report_payload([result])


def test_page_data_cannot_close_its_script_tag():
    from snapapi.html_report import render_html_report

    payload = {
        "ok": True, "passed": 1, "failed": 0, "skipped": 0, "total": 1, "duration_ms": 1,
        "suites": [{
            "name": "S", "passed": 1, "failed": 0, "skipped": 0, "total": 1, "duration_ms": 1,
            "tests": [{"name": "T", "status": "passed", "duration_ms": 1, "requests": [
                {"method": "GET", "url": "http://x/", "status_code": 200, "duration_ms": 1,
                 "response_body": "</script><script>alert(1)</script>"}
            ]}],
        }],
    }
    text = render_html_report(payload)
    assert "</script><script>alert(1)" not in text
    assert _page_data(text)["requests"][0]["respBody"] == "</script><script>alert(1)</script>"
