"""The HTML report: one self-contained page (no network), built from the report payload.

Request and response bodies and headers are stored once as JSON data in the page
and drawn when a section is opened, so a large run stays light in the browser.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

# Formatted body text shown before "Show the rest".
BODY_PREVIEW_CHARS = 20_000
SLOWEST = 5


def render_html_report(payload):
    passed = int(payload.get("passed") or 0)
    failed = int(payload.get("failed") or 0)
    skipped = int(payload.get("skipped") or 0)
    total = int(payload.get("total") or (passed + failed + skipped))
    suite_errors = sum(1 for suite in payload.get("suites") or [] if suite.get("error"))
    ok = bool(payload.get("ok", failed == 0)) and not suite_errors
    meta = payload.get("meta") or {}

    requests = []  # Page data: one entry per request, referenced by index.
    suites = payload.get("suites") or []
    tests_flat = []
    suite_html = []
    for s_index, suite in enumerate(suites):
        suite_html.append(_suite(suite, s_index, requests, tests_flat))
    body = "".join(suite_html) or '<p class="empty">No tests ran.</p>'

    headline = f"{passed} passed, {failed} failed, {skipped} skipped"
    if suite_errors:
        headline += f", {suite_errors} suite error{'s' if suite_errors != 1 else ''}"
    data = json.dumps({"requests": requests}, ensure_ascii=False, default=str)
    data = data.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light dark">
  <title>SnapAPI report — {_e(headline)}</title>
  <style>{CSS}</style>
</head>
<body data-outcome="{'passed' if ok else 'failed'}">
  <header class="top">
    <div class="top-inner">
      <div class="brand">
        <span class="logo" aria-hidden="true"><svg viewBox="0 0 24 24"><path fill="currentColor" d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/></svg></span>
        <div>
          <p class="kicker">SnapAPI report</p>
          <h1><span class="outcome {'ok' if ok else 'bad'}">{'Passed' if ok else 'Failed'}</span> {_e(headline)}</h1>
          <p class="meta-line">{_meta_line(meta, payload)}</p>
        </div>
      </div>
      <div class="stats">
        <span class="stat ok"><strong>{passed}</strong> passed</span>
        <span class="stat {'bad' if failed else ''}"><strong>{failed}</strong> failed</span>
        <span class="stat {'warn' if skipped else ''}"><strong>{skipped}</strong> skipped</span>
        <span class="stat"><strong>{total}</strong> tests</span>
        <span class="stat"><strong>{len(requests)}</strong> requests</span>
        <span class="stat"><strong>{_seconds(payload.get('duration_ms'))}</strong> total</span>
      </div>
    </div>
  </header>
  <div class="layout">
    <nav class="side" aria-label="Suites">
      <p class="side-title">Suites</p>
      {_sidebar(suites)}
    </nav>
    <main>
      {_overview(meta, payload, tests_flat, requests)}
      <div class="toolbar" role="toolbar" aria-label="Show tests">
        <div class="filters" role="group" aria-label="Filter by result">
          <button type="button" class="filter active" data-filter="all">All <span>{total}</span></button>
          <button type="button" class="filter" data-filter="failed">Failed <span>{failed}</span></button>
          <button type="button" class="filter" data-filter="passed">Passed <span>{passed}</span></button>
          <button type="button" class="filter" data-filter="skipped">Skipped <span>{skipped}</span></button>
        </div>
        <input type="search" id="search" placeholder="Search tests, tags, URLs" aria-label="Search tests, tags and URLs">
        <select id="sort" aria-label="Order">
          <option value="run">Run order</option>
          <option value="failed">Failed first</option>
          <option value="slow">Slowest first</option>
        </select>
        <button type="button" class="plain" id="expand-all">Expand all</button>
        <button type="button" class="plain" id="collapse-all">Collapse all</button>
      </div>
      <noscript><p class="empty">Bodies, headers, search and filters need JavaScript.</p></noscript>
      <div id="suites">{body}</div>
      <p class="empty" id="filter-empty" hidden>No tests match.</p>
    </main>
  </div>
  <script type="application/json" id="snapapi-data">{data}</script>
  <script>{JS.replace("__PREVIEW__", str(BODY_PREVIEW_CHARS))}</script>
</body>
</html>
"""


# --- page parts ---------------------------------------------------------------


def _meta_line(meta, payload):
    parts = []
    if meta.get("version"):
        parts.append(f"SnapAPI {_e(meta['version'])}")
    if meta.get("started"):
        parts.append(f"started {_e(meta['started'])}")
    else:
        parts.append(f"generated {_e(time.strftime('%Y-%m-%d %H:%M:%S %z'))}")
    git = meta.get("git") or {}
    if git.get("branch") or git.get("commit"):
        label = "@".join(part for part in (git.get("branch"), git.get("commit")) if part)
        if git.get("dirty"):
            label += " (uncommitted changes)"
        parts.append(f"git {_e(label)}")
    return " · ".join(parts)


def _overview(meta, payload, tests_flat, requests):
    rows = []

    def row(label, value):
        if value:
            rows.append(f"<dt>{_e(label)}</dt><dd>{value}</dd>")

    row("SnapAPI", _e(meta.get("version")))
    row("Started", _e(meta.get("started")))
    row("Duration", _e(_seconds(payload.get("duration_ms"))))
    row("Command", f"<code>{_e(meta.get('command'))}</code>" if meta.get("command") else "")
    row("Base URL", "<br>".join(f"<code>{_e(url)}</code>" for url in meta.get("base_urls") or []))
    row("Profile", _e(meta.get("profile")))
    row("Env file", _e(meta.get("env_file")))
    git = meta.get("git") or {}
    if git:
        text = " ".join(part for part in (git.get("branch"), git.get("commit")) if part)
        if git.get("dirty"):
            text += " (uncommitted changes)"
        row("Git", f"<code>{_e(text)}</code>")
    row("Python", _e(meta.get("python")))
    row("Platform", _e(meta.get("platform")))
    details = (
        f'<details class="panel run-details"><summary>Run details</summary><dl>{"".join(rows)}</dl></details>'
        if rows
        else ""
    )

    timed = [item for item in tests_flat if item["status"] != "skipped"]
    slow_tests = sorted(timed, key=lambda item: item["duration_ms"], reverse=True)[:SLOWEST]
    slow_reqs = sorted(requests, key=lambda item: item.get("ms") or 0, reverse=True)[:SLOWEST]
    if not slow_tests:
        return details
    top = (slow_tests[0]["duration_ms"] or 1) if slow_tests else 1
    test_items = "".join(
        f'<li><a href="#{item["id"]}">{_e(item["name"])}</a>'
        f'<span class="mini-bar" style="--w:{_pct(item["duration_ms"], top)}%"></span>'
        f'<span class="num">{_seconds(item["duration_ms"])}</span></li>'
        for item in slow_tests
    )
    top_req = (slow_reqs[0].get("ms") or 1) if slow_reqs else 1
    req_items = "".join(
        f'<li><a href="#{item["test"]}"><span class="method {_e(item["method"].lower())}">{_e(item["method"])}</span> '
        f'{_e(_short_url(item["url"]))}</a>'
        f'<span class="mini-bar" style="--w:{_pct(item.get("ms"), top_req)}%"></span>'
        f'<span class="num">{_seconds(item.get("ms"))}</span></li>'
        for item in slow_reqs
    )
    return (
        f'<div class="overview">{details}'
        f'<section class="panel"><h2>Slowest tests</h2><ol class="slow">{test_items}</ol></section>'
        f'<section class="panel"><h2>Slowest requests</h2><ol class="slow">{req_items}</ol></section>'
        f"</div>"
    )


def _sidebar(suites):
    if not suites:
        return ""
    longest = max((suite.get("duration_ms") or 0) for suite in suites) or 1
    items = []
    for index, suite in enumerate(suites):
        bad = suite.get("failed") or suite.get("error")
        state = "bad" if bad else "ok" if suite.get("passed") else "skip"
        ran = (suite.get("passed") or 0) + (suite.get("failed") or 0)
        items.append(
            f'<li><a href="#s-{index}" data-suite="s-{index}">'
            f'<span class="dot {state}" aria-hidden="true"></span>'
            f'<span class="side-name">{_e(suite.get("name") or "Suite")}</span>'
            f'<span class="side-count" title="passed / ran">{suite.get("passed") or 0}/{ran}</span>'
            f'<span class="side-bar" style="--w:{_pct(suite.get("duration_ms"), longest)}%" '
            f'title="{_e(_seconds(suite.get("duration_ms")))}"></span></a></li>'
        )
    return f'<ul class="side-list">{"".join(items)}</ul>'


def _suite(suite, s_index, requests, tests_flat):
    tests = suite.get("tests") or []
    source = _display_path(suite.get("source"))
    counts = []
    for key in ("passed", "failed", "skipped"):
        if suite.get(key):
            counts.append(f'<span class="count {key}">{suite[key]} {key}</span>')
    error = ""
    if suite.get("error"):
        label = suite.get("error_name") or "SUITE"
        error = f'<pre class="error"><strong>{_e(label)} failed:</strong> {_e(suite["error"])}</pre>'
    cards = "".join(
        _test(test, s_index, t_index, suite, requests, tests_flat) for t_index, test in enumerate(tests)
    )
    state = "failed" if suite.get("failed") or suite.get("error") else "passed"
    return (
        f'<section class="suite" id="s-{s_index}" data-order="{s_index}" '
        f'data-duration="{suite.get("duration_ms") or 0}" data-state="{state}">'
        f'<div class="suite-head"><h2>{_e(suite.get("name") or "Suite")}</h2>'
        f'<p class="suite-meta">{f"<code>{_e(source)}</code> · " if source else ""}'
        f'{suite.get("total", len(tests))} tests · {_seconds(suite.get("duration_ms"))} {"".join(counts)}</p></div>'
        f"{error}{cards}</section>"
    )


def _test(test, s_index, t_index, suite, requests, tests_flat):
    status = test.get("status") or "passed"
    test_id = f"t-{s_index}-{t_index}"
    name = test.get("name") or "test"
    tags = test.get("tags") or []
    reqs = test.get("requests") or []
    tests_flat.append(
        {"id": test_id, "name": name, "status": status, "duration_ms": test.get("duration_ms") or 0}
    )
    search = " ".join([name, suite.get("name") or "", *tags, *[str(req.get("url") or "") for req in reqs]])
    tag_html = "".join(f'<span class="tag">{_e(tag)}</span>' for tag in tags)
    checks = sum(len(req.get("checks") or []) for req in reqs)
    counts = f'{len(reqs)} request{"s" if len(reqs) != 1 else ""}'
    if checks:
        counts += f' · {checks} check{"s" if checks != 1 else ""}'
    error = f'<pre class="error">{_e(test["error"])}</pre>' if test.get("error") else ""
    focus = _focus_request(reqs) if status == "failed" else None
    req_html = "".join(
        _request(req, test_id, requests, open_body=(index == focus)) for index, req in enumerate(reqs)
    )
    if not req_html and not error:
        req_html = '<p class="empty small">No requests.</p>'
    return (
        f'<details class="test" id="{test_id}" data-status="{_e(status)}" data-order="{t_index}" '
        f'data-duration="{test.get("duration_ms") or 0}" data-search="{_e(search.lower())}"'
        f'{" open" if status == "failed" else ""}>'
        f'<summary class="test-head"><span class="pill {_e(status)}">{_e(status)}</span>'
        f'<span class="test-name">{_e(name)}</span>{f"<span class=tags>{tag_html}</span>" if tag_html else ""}'
        f'<span class="test-counts">{counts}</span>'
        f'<span class="time">{_seconds(test.get("duration_ms"))}</span>'
        f'<a class="permalink" href="#{test_id}" title="Link to this test" aria-label="Link to this test">#</a>'
        f"</summary><div class=\"test-body\">{error}{req_html}</div></details>"
    )


def _focus_request(reqs):
    """The request to open in a failed test: the first one with an error or failed check."""
    for index, req in enumerate(reqs):
        if req.get("error") or any(not item.get("ok") for item in req.get("checks") or []):
            return index
    return len(reqs) - 1 if reqs else None


def _request(req, test_id, requests, open_body=False):
    index = len(requests)
    method = str(req.get("method") or "?").upper()
    requests.append(
        {
            "method": method,
            "url": req.get("url") or "",
            "status": req.get("status_code"),
            "ms": req.get("duration_ms") or 0,
            "test": test_id,
            "reqHeaders": req.get("request_headers") or {},
            "respHeaders": req.get("response_headers") or {},
            "reqBody": req.get("request_body"),
            "respBody": req.get("response_body"),
        }
    )
    code = req.get("status_code")
    code_html = f'<span class="code {_status_class(code)}">{_e(code)}</span>' if code is not None else ""
    checks = req.get("checks") or []
    check_html = ""
    if checks:
        items = []
        for item in checks:
            mark = "✓" if item.get("ok") else "✗"
            why = f'<span class="why">{_e(item.get("error"))}</span>' if item.get("error") else ""
            via = f'<span class="via">{_e(item.get("via"))}</span>' if item.get("via") else ""
            items.append(
                f'<li class="{"ok" if item.get("ok") else "bad"}"><span class="mark" aria-hidden="true">{mark}</span>'
                f'<code>{_e(item.get("text"))}</code>{via}{why}</li>'
            )
        check_html = f'<ul class="checks" aria-label="Checks">{"".join(items)}</ul>'
    shown = {str(item.get("error") or "").strip() for item in checks if not item.get("ok")}
    request_error = str(req.get("error") or "").strip()
    # A failed check already shows its message; repeat only what the checks do not cover.
    if request_error and request_error in shown:
        request_error = ""
    error = f'<pre class="error">{_e(request_error)}</pre>' if request_error else ""
    parts = []
    for key, label in (
        ("reqHeaders", "Request headers"),
        ("reqBody", "Request body"),
        ("respHeaders", "Response headers"),
        ("respBody", "Response body"),
    ):
        value = requests[index][key]
        if not value:
            continue
        size = f" ({len(value)})" if isinstance(value, dict) else f" ({_size(value)})"
        opened = " open" if open_body and key == "respBody" else ""
        parts.append(
            f'<details class="part" data-part="{key}"{opened}><summary>{label}{size}</summary></details>'
        )
    return (
        f'<div class="req" data-req="{index}"><div class="req-line">'
        f'<span class="method {_e(method.lower())}">{_e(method)}</span>'
        f'<span class="url">{_e(req.get("url") or "")}</span>'
        f'<span class="req-end">{code_html}<span class="req-time">{_seconds(req.get("duration_ms"))}</span>'
        f'<button type="button" class="plain curl" title="Copy this request as a curl command">Copy curl</button>'
        f"</span></div>{check_html}{error}"
        f'{f"<div class=parts>{chr(10).join(parts)}</div>" if parts else ""}</div>'
    )


# --- helpers -------------------------------------------------------------------


def _display_path(source):
    """The suite file relative to where the run started, never the full local path."""
    if not source:
        return ""
    path = Path(source)
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except (ValueError, OSError):
        return path.name


def _short_url(url):
    text = str(url or "")
    if "://" in text:
        text = "/" + text.split("://", 1)[1].partition("/")[2]
    return text if len(text) <= 70 else text[:67] + "…"


def _size(value):
    length = len(str(value).encode("utf-8"))
    if length < 1024:
        return f"{length} B"
    return f"{length / 1024:.1f} KB"


def _pct(value, top):
    try:
        return max(2, round(float(value or 0) / float(top or 1) * 100))
    except (TypeError, ValueError, ZeroDivisionError):
        return 2


def _seconds(duration_ms):
    try:
        ms = float(duration_ms or 0)
    except (TypeError, ValueError):
        ms = 0.0
    if ms < 1000:
        return f"{ms:.0f} ms"
    return f"{ms / 1000:.2f} s"


def _status_class(code):
    try:
        number = int(code)
    except (TypeError, ValueError):
        return ""
    if 200 <= number < 300:
        return "ok"
    if 300 <= number < 400:
        return "warn"
    if number >= 400:
        return "bad"
    return ""


def _e(value):
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


CSS = """
:root {
  --bg: #f4f1ea; --card: #fffcf7; --soft: #f7f3ea; --text: #1b1f29; --muted: #5c6473;
  --border: #e4ddd0; --accent: #0f766e; --accent-soft: rgba(13,148,136,0.12);
  --ok: #067647; --ok-bg: #ecfdf3; --bad: #b42318; --bad-bg: #fef3f2; --warn: #b54708; --warn-bg: #fffaeb;
  --code: #161a22; --code-text: #e7ecf3; --top: #12151c; --top-text: #e7ecf3; --top-muted: #8b93a1;
  --sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  --shadow: 0 8px 24px rgba(18,21,28,0.05);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0f1218; --card: #171b23; --soft: #1d222c; --text: #e6e9ef; --muted: #9aa3b2;
    --border: #2a303c; --accent: #5eead4; --accent-soft: rgba(94,234,212,0.12);
    --ok: #6ee7b7; --ok-bg: rgba(16,185,129,0.14); --bad: #fda29b; --bad-bg: rgba(240,68,56,0.16);
    --warn: #fec84b; --warn-bg: rgba(247,144,9,0.14); --code: #0b0e13; --top: #0b0e13; --shadow: none;
  }
}
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
html { scroll-padding-top: 4.5rem; }
body { font-family: var(--sans); color: var(--text); background: var(--bg); line-height: 1.5; }
code { font-family: var(--mono); font-size: 0.85em; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
button, input, select { font: inherit; color: inherit; }
.top { background: var(--top); color: var(--top-text); padding: 1.4rem 1.4rem 1.2rem; }
.top-inner { max-width: 1280px; margin: 0 auto; }
.brand { display: flex; gap: 0.75rem; align-items: flex-start; }
.logo { color: #5eead4; display: inline-flex; margin-top: 0.2rem; }
.logo svg { width: 26px; height: 26px; display: block; filter: drop-shadow(0 0 6px rgba(94,234,212,0.45)); }
.kicker { margin: 0 0 0.15rem; font-size: 0.72rem; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase; color: #5eead4; }
h1 { margin: 0; font-size: 1.4rem; letter-spacing: -0.02em; display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; }
.outcome { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.06em; border-radius: 999px; padding: 0.15rem 0.6rem; }
.outcome.ok { background: rgba(16,185,129,0.2); color: #6ee7b7; }
.outcome.bad { background: rgba(240,68,56,0.25); color: #fda29b; }
.meta-line { margin: 0.25rem 0 0; color: var(--top-muted); font-size: 0.8rem; }
.stats { display: flex; flex-wrap: wrap; gap: 0.45rem; margin-top: 1rem; }
.stat { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.08); border-radius: 999px; padding: 0.25rem 0.7rem; font-size: 0.82rem; color: #c8cdd6; }
.stat strong { color: #fff; margin-right: 0.2rem; }
.stat.ok strong { color: #6ee7b7; }
.stat.bad { background: rgba(180,35,24,0.25); } .stat.bad strong { color: #fda29b; }
.stat.warn strong { color: #fec84b; }
.layout { max-width: 1280px; margin: 0 auto; display: grid; grid-template-columns: 250px minmax(0, 1fr); gap: 1.4rem; padding: 1.2rem 1.4rem 3rem; }
.side { position: sticky; top: 1rem; align-self: start; max-height: calc(100vh - 2rem); overflow: auto; }
.side-title { margin: 0 0 0.4rem; font-size: 0.72rem; font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase; color: var(--muted); }
.side-list { list-style: none; margin: 0; padding: 0; }
.side-list a { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 0.1rem 0.45rem; padding: 0.35rem 0.5rem; border-radius: 8px; color: var(--text); font-size: 0.86rem; }
.side-list a:hover { background: var(--accent-soft); text-decoration: none; }
.side-list a.hidden { opacity: 0.4; }
.side-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.side-count { color: var(--muted); font-size: 0.75rem; font-variant-numeric: tabular-nums; }
.side-bar { grid-column: 2 / 4; height: 3px; border-radius: 2px; background: linear-gradient(90deg, var(--accent) var(--w), transparent var(--w)); opacity: 0.55; }
.dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
.dot.ok { background: var(--ok); } .dot.bad { background: var(--bad); } .dot.skip { background: var(--warn); }
main { min-width: 0; }
.overview { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 0.8rem; margin-bottom: 1rem; }
.panel { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 0.75rem 0.9rem; box-shadow: var(--shadow); }
.panel h2 { margin: 0 0 0.4rem; font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.1em; color: var(--muted); }
.run-details { grid-column: 1 / -1; }
.run-details summary { font-weight: 600; cursor: pointer; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: 0.25rem 1rem; margin: 0.6rem 0 0; font-size: 0.86rem; }
dt { color: var(--muted); } dd { margin: 0; word-break: break-word; }
.slow { margin: 0; padding: 0; list-style: none; counter-reset: slow; }
.slow li { display: grid; grid-template-columns: 1fr 70px auto; gap: 0.5rem; align-items: center; font-size: 0.84rem; padding: 0.15rem 0; }
.slow li a { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text); }
.mini-bar { height: 6px; border-radius: 3px; background: linear-gradient(90deg, var(--accent) var(--w), var(--accent-soft) var(--w)); }
.num { color: var(--muted); font-variant-numeric: tabular-nums; font-size: 0.78rem; text-align: right; min-width: 4.2rem; }
.toolbar { position: sticky; top: 0; z-index: 5; display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: center; padding: 0.6rem 0; margin-bottom: 0.6rem; background: var(--bg); border-bottom: 1px solid var(--border); }
.filters { display: flex; gap: 0.3rem; flex-wrap: wrap; }
.filter { border: 1px solid var(--border); background: var(--card); border-radius: 8px; padding: 0.3rem 0.65rem; font-size: 0.82rem; font-weight: 600; cursor: pointer; }
.filter span { color: var(--muted); font-weight: 500; margin-left: 0.15rem; }
.filter.active { background: var(--accent); border-color: var(--accent); color: #fff; }
@media (prefers-color-scheme: dark) { .filter.active { color: #0b0e13; } }
.filter.active span { color: inherit; opacity: 0.8; }
#search { flex: 1 1 14rem; min-width: 10rem; border: 1px solid var(--border); background: var(--card); border-radius: 8px; padding: 0.32rem 0.6rem; font-size: 0.85rem; }
#sort { border: 1px solid var(--border); background: var(--card); border-radius: 8px; padding: 0.3rem 0.4rem; font-size: 0.82rem; }
.plain { border: 1px solid var(--border); background: var(--card); border-radius: 8px; padding: 0.28rem 0.6rem; font-size: 0.8rem; cursor: pointer; }
.plain:hover { border-color: var(--accent); }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.suite { margin: 0 0 1.4rem; }
.suite-head h2 { margin: 0; font-size: 1.08rem; letter-spacing: -0.01em; }
.suite-meta { margin: 0.1rem 0 0.6rem; color: var(--muted); font-size: 0.82rem; display: flex; flex-wrap: wrap; gap: 0.3rem 0.5rem; align-items: center; }
.count { font-size: 0.72rem; border-radius: 6px; padding: 0.02rem 0.4rem; }
.count.passed { background: var(--ok-bg); color: var(--ok); } .count.failed { background: var(--bad-bg); color: var(--bad); } .count.skipped { background: var(--warn-bg); color: var(--warn); }
.test { background: var(--card); border: 1px solid var(--border); border-radius: 12px; margin: 0 0 0.55rem; box-shadow: var(--shadow); }
.test[data-status="failed"] { border-left: 3px solid var(--bad); }
.test:target { outline: 2px solid var(--accent); }
.test-head { display: flex; flex-wrap: wrap; align-items: center; gap: 0.35rem 0.6rem; padding: 0.65rem 0.9rem; cursor: pointer; list-style: none; }
.test-head::-webkit-details-marker { display: none; }
.test-head::before { content: "▸"; color: var(--muted); font-size: 0.8rem; transition: transform 0.15s; }
.test[open] > .test-head::before { transform: rotate(90deg); }
.test-name { font-weight: 600; flex: 1 1 14rem; }
.test-counts, .time { color: var(--muted); font-size: 0.78rem; font-variant-numeric: tabular-nums; }
.permalink { color: var(--muted); font-weight: 700; padding: 0 0.2rem; opacity: 0; }
.test-head:hover .permalink, .permalink:focus { opacity: 1; }
.test-body { padding: 0 0.9rem 0.8rem; }
.pill { border-radius: 999px; padding: 0.1rem 0.55rem; font-size: 0.7rem; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase; }
.pill.passed { background: var(--ok-bg); color: var(--ok); } .pill.failed { background: var(--bad-bg); color: var(--bad); } .pill.skipped { background: var(--warn-bg); color: var(--warn); }
.tags { display: flex; flex-wrap: wrap; gap: 0.25rem; }
.tag { font-size: 0.72rem; color: var(--accent); background: var(--accent-soft); border-radius: 6px; padding: 0.05rem 0.4rem; }
.error { margin: 0.5rem 0 0; padding: 0.55rem 0.7rem; background: var(--bad-bg); color: var(--bad); border-radius: 8px; font-family: var(--mono); font-size: 0.8rem; white-space: pre-wrap; word-break: break-word; }
.req { margin: 0.55rem 0 0; padding: 0.6rem 0.7rem; background: var(--soft); border-radius: 10px; }
.req-line { display: flex; flex-wrap: wrap; align-items: center; gap: 0.4rem 0.6rem; font-size: 0.86rem; }
.req-end { display: flex; align-items: center; gap: 0.45rem; margin-left: auto; }
.method { font-family: var(--mono); font-size: 0.72rem; font-weight: 700; border-radius: 6px; padding: 0.1rem 0.4rem; color: #0f766e; background: rgba(13,148,136,0.14); }
.method.post, .method.put { color: #1d4ed8; background: rgba(59,130,246,0.14); }
.method.patch { color: #6d28d9; background: rgba(139,92,246,0.14); }
.method.delete { color: #b42318; background: rgba(240,68,56,0.14); }
@media (prefers-color-scheme: dark) {
  .method { color: #5eead4; } .method.post, .method.put { color: #93c5fd; } .method.patch { color: #c4b5fd; } .method.delete { color: #fda29b; }
}
.url { font-family: var(--mono); font-size: 0.8rem; word-break: break-all; flex: 1 1 14rem; min-width: 0; }
.code { font-weight: 700; font-variant-numeric: tabular-nums; border-radius: 6px; padding: 0.05rem 0.4rem; }
.code.ok { color: var(--ok); background: var(--ok-bg); } .code.bad { color: var(--bad); background: var(--bad-bg); } .code.warn { color: var(--warn); background: var(--warn-bg); }
.req-time { color: var(--muted); font-size: 0.78rem; font-variant-numeric: tabular-nums; }
.curl { font-size: 0.72rem; padding: 0.12rem 0.45rem; }
.checks { list-style: none; margin: 0.45rem 0 0; padding: 0; display: grid; gap: 0.15rem; }
.checks li { display: flex; flex-wrap: wrap; gap: 0.1rem 0.45rem; align-items: baseline; font-size: 0.82rem; }
.checks .mark { font-weight: 700; width: 1rem; text-align: center; }
.checks .ok .mark { color: var(--ok); } .checks .bad .mark { color: var(--bad); }
.checks code { word-break: break-word; }
.checks .bad code { color: var(--bad); }
.why { flex-basis: 100%; margin-left: 1.45rem; color: var(--bad); font-size: 0.78rem; white-space: pre-wrap; }
.via { color: var(--muted); font-size: 0.74rem; }
.parts { display: flex; flex-direction: column; gap: 0.1rem; margin-top: 0.35rem; }
.part > summary { cursor: pointer; color: var(--muted); font-size: 0.78rem; font-weight: 600; width: fit-content; }
.part > summary:hover { color: var(--text); }
pre.body { margin: 0.35rem 0 0.2rem; padding: 0.65rem 0.8rem; background: var(--code); color: var(--code-text); border-radius: 8px; overflow: auto; font-family: var(--mono); font-size: 0.78rem; line-height: 1.45; white-space: pre-wrap; word-break: break-word; max-height: 28rem; }
.more { margin: 0.2rem 0 0.4rem; }
.note { color: var(--muted); font-size: 0.76rem; margin: 0.2rem 0; }
.tok-key { color: #5eead4; } .tok-str { color: #f3d19e; } .tok-num { color: #fdba74; } .tok-kw { color: #99f6e4; } .tok-p { color: #64748b; } .tok-h { color: #93c5fd; }
.empty { color: var(--muted); } .small { font-size: 0.82rem; margin: 0.4rem 0 0; }
[hidden] { display: none !important; }
@media (max-width: 900px) {
  .layout { grid-template-columns: 1fr; padding: 1rem; }
  .side { position: static; max-height: none; }
  .side-list { display: flex; flex-wrap: wrap; gap: 0.25rem; }
  .side-bar { display: none; }
}
@media print {
  .side, .toolbar, .curl, .permalink, .overview .run-details summary { display: none !important; }
  .layout { display: block; padding: 0; }
  body { background: #fff; color: #000; }
  .top { background: #fff; color: #000; border-bottom: 2px solid #000; }
  .stat { color: #000; border-color: #999; } .stat strong { color: #000; }
  .test, .panel { box-shadow: none; break-inside: avoid; }
  pre.body { max-height: none; }
}
"""


JS = r"""
(function () {
  var data = JSON.parse(document.getElementById("snapapi-data").textContent);
  var PREVIEW = __PREVIEW__;
  var tests = Array.prototype.slice.call(document.querySelectorAll(".test"));
  var suites = Array.prototype.slice.call(document.querySelectorAll(".suite"));
  var state = { filter: "all", query: "" };

  function esc(text) {
    return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  // --- bodies and headers, drawn when opened ---
  var TOKEN = /("(?:\\.|[^"\\])*")(\s*:)?|(-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)|\b(true|false|null)\b|([\[\]{},:])|(\s+)|([^\s\[\]{},:"]+)/g;
  function highlight(text) {
    return text.replace(TOKEN, function (m, str, colon, num, lit, punct, space, other) {
      if (str !== undefined) {
        return colon ? '<span class="tok-key">' + esc(str) + '</span><span class="tok-p">' + esc(colon) + "</span>"
                     : '<span class="tok-str">' + esc(str) + "</span>";
      }
      if (num !== undefined) return '<span class="tok-num">' + num + "</span>";
      if (lit !== undefined) return '<span class="tok-kw">' + lit + "</span>";
      if (punct !== undefined) return '<span class="tok-p">' + punct + "</span>";
      if (space !== undefined) return space;
      return esc(other);
    });
  }
  function formatBody(value) {
    if (value === null || value === undefined) return { text: "", json: false, note: "" };
    var text = typeof value === "string" ? value : JSON.stringify(value);
    var cut = text.match(/\.\.\. \((\d+) bytes\)$/);
    var trimmed = text.trim();
    if (trimmed.charAt(0) === "{" || trimmed.charAt(0) === "[") {
      try { return { text: JSON.stringify(JSON.parse(trimmed), null, 2), json: true, note: "" }; } catch (e) { /* not JSON */ }
    }
    return { text: text, json: false, note: cut ? "Cut at " + Math.round(cut[1] / 1024) + " KB in the report." : "" };
  }
  function headerText(headers) {
    return Object.keys(headers).map(function (k) {
      var v = headers[k];
      return '<span class="tok-h">' + esc(k) + '</span><span class="tok-p">:</span> ' + esc(Array.isArray(v) ? v.join(", ") : v);
    }).join("\n");
  }
  function drawPart(part) {
    if (part.getAttribute("data-drawn")) return;
    part.setAttribute("data-drawn", "1");
    var req = data.requests[+part.closest(".req").getAttribute("data-req")];
    var key = part.getAttribute("data-part");
    var pre = document.createElement("pre");
    pre.className = "body";
    if (key === "reqHeaders" || key === "respHeaders") {
      pre.innerHTML = headerText(req[key]);
      part.appendChild(pre);
      return;
    }
    var body = formatBody(req[key]);
    var shown = body.text.length > PREVIEW ? body.text.slice(0, PREVIEW) : body.text;
    pre.innerHTML = body.json ? highlight(shown) : esc(shown);
    part.appendChild(pre);
    if (body.note) {
      var note = document.createElement("p");
      note.className = "note";
      note.textContent = body.note;
      part.appendChild(note);
    }
    if (shown.length < body.text.length) {
      var more = document.createElement("button");
      more.type = "button";
      more.className = "plain more";
      more.textContent = "Show the rest (" + Math.round((body.text.length - shown.length) / 1024) + " KB more)";
      more.addEventListener("click", function () {
        pre.innerHTML = body.json ? highlight(body.text) : esc(body.text);
        more.remove();
      });
      part.appendChild(more);
    }
  }
  document.addEventListener("toggle", function (event) {
    var el = event.target;
    if (el.classList && el.classList.contains("part") && el.open) drawPart(el);
  }, true);
  document.querySelectorAll(".part[open]").forEach(drawPart);

  // --- copy as curl ---
  function quote(text) { return "'" + String(text).replace(/'/g, "'\\''") + "'"; }
  function curl(req) {
    var out = ["curl -X " + req.method + " " + quote(req.url)];
    Object.keys(req.reqHeaders || {}).forEach(function (k) {
      var v = req.reqHeaders[k];
      out.push("  -H " + quote(k + ": " + (Array.isArray(v) ? v.join(", ") : v)));
    });
    if (req.reqBody !== null && req.reqBody !== undefined && req.reqBody !== "") {
      out.push("  --data-raw " + quote(typeof req.reqBody === "string" ? req.reqBody : JSON.stringify(req.reqBody)));
    }
    return out.join(" \\\n");
  }
  function copy(text, button) {
    function done() {
      var label = button.textContent;
      button.textContent = "Copied";
      setTimeout(function () { button.textContent = label; }, 1400);
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, fallback);
    } else {
      fallback();
    }
    function fallback() {
      var area = document.createElement("textarea");
      area.value = text;
      document.body.appendChild(area);
      area.select();
      try { document.execCommand("copy"); done(); } catch (e) { window.prompt("Copy:", text); }
      area.remove();
    }
  }
  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest(".curl");
    if (!button) return;
    event.preventDefault();
    var req = data.requests[+button.closest(".req").getAttribute("data-req")];
    var text = curl(req);
    if (/\*\*\*/.test(text)) text = "# Values shown as *** were hidden in the report; fill them in.\n" + text;
    copy(text, button);
  });

  // --- filter, search, order ---
  function apply() {
    var query = state.query;
    var visible = 0;
    tests.forEach(function (el) {
      var show = (state.filter === "all" || el.getAttribute("data-status") === state.filter) &&
                 (!query || el.getAttribute("data-search").indexOf(query) !== -1);
      el.hidden = !show;
      if (show) visible += 1;
    });
    suites.forEach(function (suite) {
      var any = !!suite.querySelector(".test:not([hidden])");
      var errorOnly = !suite.querySelector(".test") && suite.querySelector(".error");
      suite.hidden = !any && !(errorOnly && state.filter !== "passed" && state.filter !== "skipped" && !query);
      var link = document.querySelector('.side-list a[data-suite="' + suite.id + '"]');
      if (link) link.classList.toggle("hidden", suite.hidden);
    });
    document.getElementById("filter-empty").hidden = visible > 0 || suites.some(function (s) { return !s.hidden; });
  }
  document.querySelectorAll("[data-filter]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.filter = btn.getAttribute("data-filter");
      document.querySelectorAll("[data-filter]").forEach(function (b) { b.classList.toggle("active", b === btn); });
      apply();
    });
  });
  document.getElementById("search").addEventListener("input", function (event) {
    state.query = event.target.value.trim().toLowerCase();
    apply();
  });
  var RANK = { failed: 0, skipped: 1, passed: 2 };
  function sortBy(mode) {
    function key(el) {
      if (mode === "slow") return -parseFloat(el.getAttribute("data-duration"));
      if (mode === "failed") {
        var status = el.getAttribute("data-status") || el.getAttribute("data-state");
        return (RANK[status] !== undefined ? RANK[status] : 2) * 1e9 + +el.getAttribute("data-order");
      }
      return +el.getAttribute("data-order");
    }
    function order(list, parent) {
      list.slice().sort(function (a, b) { return key(a) - key(b) || +a.getAttribute("data-order") - +b.getAttribute("data-order"); })
        .forEach(function (el) { parent.appendChild(el); });
    }
    var holder = document.getElementById("suites");
    order(suites, holder);
    suites.forEach(function (suite) { order(Array.prototype.slice.call(suite.querySelectorAll(".test")), suite); });
  }
  document.getElementById("sort").addEventListener("change", function (event) { sortBy(event.target.value); });
  document.getElementById("expand-all").addEventListener("click", function () { tests.forEach(function (t) { if (!t.hidden) t.open = true; }); });
  document.getElementById("collapse-all").addEventListener("click", function () { tests.forEach(function (t) { t.open = false; }); });

  // --- links to tests ---
  function openTarget() {
    var id = decodeURIComponent(location.hash.slice(1));
    var el = id && document.getElementById(id);
    if (!el) return;
    if (el.classList.contains("test")) {
      el.hidden = false;
      el.open = true;
    }
    el.scrollIntoView({ block: "start" });
  }
  window.addEventListener("hashchange", openTarget);
  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest(".permalink");
    if (!link) return;
    // Inside <summary>: follow the link without collapsing the test.
    event.preventDefault();
    history.replaceState(null, "", link.getAttribute("href"));
    openTarget();
  });
  openTarget();

  // --- print: everything expanded ---
  window.addEventListener("beforeprint", function () { tests.forEach(function (t) { t.open = true; }); });
})();
"""
